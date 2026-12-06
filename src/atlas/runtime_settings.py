"""Allowlisted runtime ingestion settings.

Runtime settings live in ``system_config`` under namespaced keys. Resolution is
database override, then environment value, then code default. The same module is
used by the settings API and the worker so the two processes cannot disagree.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from atlas.config import Settings
from atlas.models import SystemConfig

logger = logging.getLogger("atlas.runtime_settings")

SettingValue = bool | float
SettingSource = Literal["database", "environment", "default"]
SettingKind = Literal["boolean", "number"]

FORMULA_ENRICHMENT_KEY = "settings.ingestion.formula_enrichment"
LLAMAPARSE_FALLBACK_ENABLED_KEY = "settings.ingestion.llamaparse_fallback_enabled"
QUALITY_THRESHOLD_KEY = "settings.ingestion.quality_threshold"


@dataclass(frozen=True)
class SettingDefinition:
    name: str
    key: str
    field: str
    kind: SettingKind
    default: SettingValue
    minimum: float | None = None
    maximum: float | None = None

    @property
    def constraints(self) -> dict[str, Any]:
        if self.kind == "boolean":
            return {"type": "boolean"}
        return {"type": "number", "minimum": self.minimum, "maximum": self.maximum}

    def parse(self, value: object) -> tuple[bool, SettingValue | None]:
        if self.kind == "boolean":
            if isinstance(value, bool):
                return True, value
            return False, None
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return False, None
        number = float(value)
        if not math.isfinite(number):
            return False, None
        if self.minimum is not None and number < self.minimum:
            return False, None
        if self.maximum is not None and number > self.maximum:
            return False, None
        return True, number


DEFINITIONS: tuple[SettingDefinition, ...] = (
    SettingDefinition(
        name="formula_enrichment",
        key=FORMULA_ENRICHMENT_KEY,
        field="docling_formula_enrichment",
        kind="boolean",
        default=True,
    ),
    SettingDefinition(
        name="llamaparse_fallback_enabled",
        key=LLAMAPARSE_FALLBACK_ENABLED_KEY,
        field="llamaparse_fallback_enabled",
        kind="boolean",
        default=True,
    ),
    SettingDefinition(
        name="quality_threshold",
        key=QUALITY_THRESHOLD_KEY,
        field="ingestion_quality_threshold",
        kind="number",
        default=0.5,
        minimum=0.0,
        maximum=1.0,
    ),
)
DEFINITIONS_BY_NAME = {definition.name: definition for definition in DEFINITIONS}


@dataclass(frozen=True)
class IngestionRuntimeSettings:
    """The values captured for one ingestion job."""

    formula_enrichment: bool
    llamaparse_fallback_enabled: bool
    quality_threshold: float

    @classmethod
    def from_settings(cls, settings: Settings) -> IngestionRuntimeSettings:
        return cls(
            formula_enrichment=settings.docling_formula_enrichment,
            llamaparse_fallback_enabled=settings.llamaparse_fallback_enabled,
            quality_threshold=settings.ingestion_quality_threshold,
        )

    @classmethod
    def from_snapshot(cls, value: object) -> IngestionRuntimeSettings | None:
        if not isinstance(value, Mapping):
            return None
        parsed: dict[str, SettingValue] = {}
        for definition in DEFINITIONS:
            if definition.name not in value:
                return None
            valid, setting = definition.parse(value[definition.name])
            if not valid or setting is None:
                return None
            parsed[definition.name] = setting
        return cls(
            formula_enrichment=bool(parsed["formula_enrichment"]),
            llamaparse_fallback_enabled=bool(parsed["llamaparse_fallback_enabled"]),
            quality_threshold=float(parsed["quality_threshold"]),
        )

    def as_snapshot(self) -> dict[str, SettingValue]:
        return {
            "formula_enrichment": self.formula_enrichment,
            "llamaparse_fallback_enabled": self.llamaparse_fallback_enabled,
            "quality_threshold": self.quality_threshold,
        }


@dataclass(frozen=True)
class ResolvedSetting:
    definition: SettingDefinition
    effective: SettingValue
    default: SettingValue
    reset_value: SettingValue
    source: SettingSource

    def as_dict(self) -> dict[str, Any]:
        return {
            "effective": self.effective,
            "default": self.default,
            "reset_value": self.reset_value,
            "source": self.source,
            "constraints": self.definition.constraints,
        }


@dataclass(frozen=True)
class IngestionSettingsView:
    settings: tuple[ResolvedSetting, ...]
    runtime: IngestionRuntimeSettings

    def as_dict(self) -> dict[str, Any]:
        return {
            "ingestion": {setting.definition.name: setting.as_dict() for setting in self.settings}
        }


class IngestionSettingsValidationError(Exception):
    def __init__(self, fields: dict[str, dict[str, Any]]) -> None:
        super().__init__("The ingestion settings are invalid.")
        self.fields = fields


def validate_ingestion_update(payload: object) -> IngestionRuntimeSettings:
    """Validate the whole section, reporting every invalid field at once."""

    if not isinstance(payload, Mapping):
        raise IngestionSettingsValidationError(
            {
                "body": _field_error(
                    "settings.field.body",
                    "Expected an object with the three ingestion settings.",
                )
            }
        )

    fields: dict[str, dict[str, Any]] = {}
    values: dict[str, SettingValue] = {}
    for definition in DEFINITIONS:
        if definition.name not in payload:
            fields[definition.name] = _field_error(
                "settings.field.required",
                "This setting is required.",
            )
            continue
        valid, value = definition.parse(payload[definition.name])
        if not valid or value is None:
            raw = payload[definition.name]
            if (
                definition.kind == "number"
                and isinstance(raw, (int, float))
                and not isinstance(raw, bool)
                and math.isfinite(float(raw))
            ):
                fields[definition.name] = _range_error(definition)
            else:
                fields[definition.name] = _invalid_field_error(definition)
            continue
        values[definition.name] = value

    for name in payload:
        if name not in DEFINITIONS_BY_NAME:
            fields[str(name)] = _field_error(
                "settings.field.unknown",
                "This setting is not allowlisted.",
            )

    if fields:
        raise IngestionSettingsValidationError(fields)

    return IngestionRuntimeSettings(
        formula_enrichment=bool(values["formula_enrichment"]),
        llamaparse_fallback_enabled=bool(values["llamaparse_fallback_enabled"]),
        quality_threshold=float(values["quality_threshold"]),
    )


def _invalid_field_error(definition: SettingDefinition) -> dict[str, Any]:
    if definition.kind == "boolean":
        return _field_error(
            "settings.field.boolean",
            "Expected true or false.",
        )
    params = {
        "minimum": definition.minimum,
        "maximum": definition.maximum,
    }
    return _field_error(
        "settings.field.number",
        "Expected a number between 0 and 1.",
        **params,
    )


def _range_error(definition: SettingDefinition) -> dict[str, Any]:
    return _field_error(
        "settings.field.range",
        "Must be between 0 and 1.",
        minimum=definition.minimum,
        maximum=definition.maximum,
    )


def _field_error(code: str, message: str, **params: Any) -> dict[str, Any]:
    return {"code": code, "message": message, "params": params}


async def resolve_ingestion_settings(
    session: AsyncSession, settings: Settings
) -> IngestionSettingsView:
    keys = [definition.key for definition in DEFINITIONS]
    rows = {
        row.key: row.value
        for row in (await session.scalars(select(SystemConfig).where(SystemConfig.key.in_(keys))))
    }

    resolved: list[ResolvedSetting] = []
    for definition in DEFINITIONS:
        environment_configured = definition.field in settings.model_fields_set
        environment_value = getattr(settings, definition.field)
        valid_environment, parsed_environment = definition.parse(environment_value)
        if not valid_environment or parsed_environment is None:
            # Settings normally rejects this at boot; do not trust a bad value.
            environment_configured = False
            parsed_environment = definition.default
        reset_value = parsed_environment if environment_configured else definition.default
        effective = reset_value
        source: SettingSource = "environment" if environment_configured else "default"

        if definition.key in rows:
            valid, override = definition.parse(rows[definition.key])
            if valid and override is not None:
                effective = override
                source = "database"
            else:
                logger.warning(
                    "ignoring invalid stored override for runtime setting %s",
                    definition.key,
                    extra={"setting_key": definition.key},
                )

        resolved.append(
            ResolvedSetting(
                definition=definition,
                effective=effective,
                default=definition.default,
                reset_value=reset_value,
                source=source,
            )
        )

    values = {setting.definition.name: setting.effective for setting in resolved}
    return IngestionSettingsView(
        settings=tuple(resolved),
        runtime=IngestionRuntimeSettings(
            formula_enrichment=bool(values["formula_enrichment"]),
            llamaparse_fallback_enabled=bool(values["llamaparse_fallback_enabled"]),
            quality_threshold=float(values["quality_threshold"]),
        ),
    )


async def save_ingestion_settings(session: AsyncSession, values: IngestionRuntimeSettings) -> None:
    snapshot = values.as_snapshot()
    for definition in DEFINITIONS:
        stored = await session.get(SystemConfig, definition.key)
        if stored is None:
            session.add(SystemConfig(key=definition.key, value=snapshot[definition.name]))
        else:
            stored.value = snapshot[definition.name]
    await session.commit()


async def reset_ingestion_settings(session: AsyncSession) -> None:
    await session.execute(
        delete(SystemConfig).where(
            SystemConfig.key.in_([definition.key for definition in DEFINITIONS])
        )
    )
    await session.commit()


__all__ = [
    "FORMULA_ENRICHMENT_KEY",
    "LLAMAPARSE_FALLBACK_ENABLED_KEY",
    "QUALITY_THRESHOLD_KEY",
    "IngestionRuntimeSettings",
    "IngestionSettingsValidationError",
    "IngestionSettingsView",
    "ResolvedSetting",
    "SettingDefinition",
    "reset_ingestion_settings",
    "resolve_ingestion_settings",
    "save_ingestion_settings",
    "validate_ingestion_update",
]
