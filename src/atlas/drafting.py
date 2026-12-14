"""Evidence-grounded AI concept drafts.

The model never writes a canonical page. It receives a small set of approved
source-page evidence records, returns claims that cite those records, and the
service persists a draft only when every claim resolves back to the supplied
evidence. A router failure leaves a retryable draft behind instead of losing
the student's request.
"""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass
from typing import Any, cast

import httpx
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from atlas.config import Settings
from atlas.evidence import EvidenceRecord, EvidenceResolver, ResolvedEvidence
from atlas.language import LanguageSource, UserLanguage
from atlas.models import WikiEvidence, WikiPage, utcnow
from atlas.review import ReviewService
from atlas.sensitivity import may_leave_machine
from atlas.usage import record_response_usage
from atlas.wiki import (
    OFFICIAL_SOURCE_KINDS,
    PAGE_ID_RE,
    WikiError,
    WikiPageRecord,
    WikiService,
    isoformat,
    slugify,
)

logger = logging.getLogger("atlas.drafting")

DRAFT_SCHEMA_NAME = "atlas_concept_draft"
MAX_EVIDENCE_PER_SOURCE_PAGE = 2
ROUTER_FAILURE_CODES = {
    "drafting.router_timeout",
    "drafting.router_unreachable",
    "drafting.router_auth_failed",
    "drafting.router_error",
}
FAILED_DRAFT_BODY: dict[UserLanguage, str] = {
    "en": (
        "The concept draft could not be generated yet. The request is saved so it "
        "can be retried without losing the topic."
    ),
    "fr": (
        "Le brouillon de concept n'a pas encore pu être généré. La demande est "
        "enregistrée afin de pouvoir réessayer sans perdre le sujet."
    ),
}
FAILED_DRAFT_FOOTER: dict[UserLanguage, str] = {
    "en": (
        "This page has no evidence and cannot be approved until a new draft is "
        "generated from approved source material."
    ),
    "fr": (
        "Cette page n'a aucune preuve et ne peut pas être approuvée tant qu'un "
        "nouveau brouillon n'est pas généré à partir de sources approuvées."
    ),
}
LANGUAGE_NAMES: dict[UserLanguage, str] = {"en": "English", "fr": "French"}
FRENCH_ACCENTS = re.compile(r"[àâçéèêëîïôûùüÿœæ]", re.IGNORECASE)
FRENCH_WORDS = {
    "au",
    "aux",
    "avec",
    "ce",
    "ces",
    "comment",
    "dans",
    "de",
    "des",
    "du",
    "elle",
    "en",
    "est",
    "et",
    "explique",
    "fonction",
    "la",
    "le",
    "les",
    "pour",
    "que",
    "qui",
    "recursive",
    "récursion",
    "récursive",
    "sur",
    "un",
    "une",
}
ENGLISH_WORDS = {
    "a",
    "and",
    "are",
    "concept",
    "explain",
    "for",
    "function",
    "how",
    "in",
    "is",
    "of",
    "recursion",
    "recursive",
    "the",
    "to",
    "what",
    "with",
}

DRAFT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["title", "claims", "concepts", "tags"],
    "properties": {
        "title": {"type": "string"},
        "claims": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["text", "evidence_ids"],
                "properties": {
                    "text": {"type": "string"},
                    "evidence_ids": {
                        "type": "array",
                        "minItems": 1,
                        "items": {"type": "string"},
                    },
                },
            },
        },
        "concepts": {"type": "array", "items": {"type": "string"}},
        "tags": {"type": "array", "items": {"type": "string"}},
    },
}

SYSTEM_PROMPT = (
    "You draft ATLAS wiki concept pages from approved course evidence. Use only "
    "the supplied evidence. Every claim must cite at least one evidence_id. "
    "Never invent facts, sources, page numbers, or quotes. Write in the requested "
    "language. Preserve source-language technical terms, names, acronyms, code "
    "identifiers, and quoted evidence exactly as they appear. Return only the "
    "strict JSON object requested by the schema."
)


class DraftingError(WikiError):
    """Stable drafting error translated by the API layer."""


@dataclass(frozen=True)
class ConceptDraft:
    page: WikiPageRecord
    lint: dict[str, Any]
    commit: str | None
    review_item: dict[str, Any]
    language: UserLanguage
    language_source: LanguageSource
    evidence: list[ResolvedEvidence]


@dataclass(frozen=True)
class _Claim:
    text: str
    evidence_ids: list[str]


def detect_language(text: str) -> UserLanguage | None:
    """Detect an obvious request language without translating source text."""

    folded = text.casefold()
    if FRENCH_ACCENTS.search(folded):
        return "fr"
    words = set(re.findall(r"[a-zà-ÿ]+", folded))
    french_score = len(words & FRENCH_WORDS)
    english_score = len(words & ENGLISH_WORDS)
    if french_score >= 2 and french_score > english_score:
        return "fr"
    if english_score > french_score:
        return "en"
    return None


def resolve_request_language(
    text: str,
    requested: UserLanguage | None,
    ui_language: UserLanguage,
) -> tuple[UserLanguage, LanguageSource]:
    if requested is not None:
        return requested, "request"
    detected = detect_language(text)
    if detected is not None:
        return detected, "request"
    return ui_language, "ui"


class DraftingService:
    """Turn approved evidence into one reviewable concept draft."""

    def __init__(
        self,
        settings: Settings,
        wiki: WikiService,
        review: ReviewService,
        *,
        http_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.wiki = wiki
        self.review = review
        self.http_transport = http_transport

    async def draft_concept(
        self,
        session: AsyncSession,
        *,
        actor: str,
        course: str,
        topic: str,
        requested_language: UserLanguage | None,
        ui_language: UserLanguage,
        exam_critical: bool = False,
    ) -> ConceptDraft:
        clean_topic = " ".join(topic.split()).strip()
        if not clean_topic:
            raise DraftingError(
                "drafting.topic_required",
                "A topic is required to draft a concept page.",
                status_code=422,
            )
        language, language_source = resolve_request_language(
            clean_topic,
            requested_language,
            ui_language,
        )
        evidence = await self._retrieve_evidence(
            session,
            course,
            clean_topic,
            require_official=exam_critical,
        )
        if not evidence:
            raise DraftingError(
                "drafting.evidence_unavailable",
                "No approved source evidence is available for that course topic.",
                status_code=409,
                details={
                    "course": course,
                    "topic": clean_topic,
                    "requires_official": exam_critical,
                },
            )

        evidence_by_id = {f"E{index}": item for index, item in enumerate(evidence, start=1)}
        try:
            content = await self._generate(
                session,
                actor=actor,
                topic=clean_topic,
                course=course,
                language=language,
                evidence_by_id=evidence_by_id,
            )
            title, claims, concepts, tags = self._parse_draft(content, evidence_by_id)
        except DraftingError as exc:
            if exc.code not in ROUTER_FAILURE_CODES:
                raise
            logger.warning(
                "concept draft failed course=%s code=%s topic=%r",
                course,
                exc.code,
                clean_topic,
            )
            page = await self._save_failed_draft(
                session,
                actor=actor,
                course=course,
                topic=clean_topic,
                language=language,
                language_source=language_source,
                error=exc,
                exam_critical=exam_critical,
            )
            exc.details = {
                **exc.details,
                "page_id": page.id,
                "draft_saved": True,
                "retryable": True,
            }
            raise

        used_ids = list(
            dict.fromkeys(evidence_id for claim in claims for evidence_id in claim.evidence_ids)
        )
        used_evidence = [evidence_by_id[evidence_id] for evidence_id in used_ids]
        sources = [
            {
                "source_id": item.source_id,
                "page": cast(int, item.page),
                "quote": item.quote,
                "bbox": item.bbox,
            }
            for item in used_evidence
        ]
        body = self._render_body(title, claims, evidence_by_id)
        page, lint, commit = await self.wiki.create_draft_page(
            session,
            actor=actor,
            course=course,
            page_type="concept",
            title=title,
            body=body,
            origin=self._origin(used_evidence),
            ai_generated=True,
            sources=sources,
            concepts=self._normalize_concepts(concepts, course, title),
            tags=self._normalize_tags(tags),
            exam_critical=exam_critical,
            extra_frontmatter={
                "drafting": {
                    "topic": clean_topic,
                    "language": language,
                    "language_source": language_source,
                    "model": self.settings.chat_model,
                    "generated_at": isoformat(utcnow()),
                    "evidence_count": len(used_evidence),
                }
            },
        )
        item = await self.review.submit(
            session,
            actor=actor,
            kind="wiki_page",
            target_id=page.id,
            tier="exam-critical" if exam_critical else "normal",
            reason="AI concept draft grounded in approved source evidence.",
        )
        return ConceptDraft(
            page=page,
            lint=lint,
            commit=commit,
            review_item=item,
            language=language,
            language_source=language_source,
            evidence=used_evidence,
        )

    async def _retrieve_evidence(
        self,
        session: AsyncSession,
        course: str,
        topic: str,
        *,
        require_official: bool = False,
    ) -> list[ResolvedEvidence]:
        pages = await self._candidate_source_pages(session, course, topic)
        resolver = EvidenceResolver(session, public_base_url=self.settings.public_base_url)
        evidence: list[ResolvedEvidence] = []
        for page in pages:
            rows = list(
                await session.scalars(
                    select(WikiEvidence)
                    .where(WikiEvidence.page_id == page.id)
                    .order_by(WikiEvidence.position)
                )
            )
            records = [
                EvidenceRecord(
                    source_id=row.source_ref,
                    page=row.page_number,
                    quote=row.quote,
                    bbox=[float(value) for value in row.bbox],
                )
                for row in rows
            ]
            page_evidence = await resolver.resolve_many(records)
            accepted = 0
            for item in page_evidence:
                if (
                    not item.resolved
                    or item.issues
                    or item.page is None
                    or item.source is None
                    or not item.quote.strip()
                    or item.source.status != "ready"
                    or not may_leave_machine(item.source.sensitivity)
                    or (require_official and item.source.kind not in OFFICIAL_SOURCE_KINDS)
                ):
                    continue
                evidence.append(item)
                accepted += 1
                if (
                    len(evidence) >= self.settings.drafting_max_evidence
                    or accepted >= MAX_EVIDENCE_PER_SOURCE_PAGE
                ):
                    break
            if len(evidence) >= self.settings.drafting_max_evidence:
                break
        return evidence

    async def _candidate_source_pages(
        self,
        session: AsyncSession,
        course: str,
        topic: str,
    ) -> list[WikiPage]:
        base = select(WikiPage).where(
            WikiPage.course == course,
            WikiPage.type == "source",
            WikiPage.status == "approved",
        )
        term = topic.strip()
        if not term:
            return []
        french_query = func.websearch_to_tsquery("french", term)
        english_query = func.websearch_to_tsquery("english", term)
        rank = func.greatest(
            func.ts_rank_cd(WikiPage.tsv_french, french_query),
            func.ts_rank_cd(WikiPage.tsv_english, english_query),
        )
        return list(
            await session.scalars(
                base.where(
                    or_(
                        WikiPage.tsv_french.op("@@")(french_query),
                        WikiPage.tsv_english.op("@@")(english_query),
                        WikiPage.title.ilike(f"%{term}%"),
                    )
                )
                .order_by(rank.desc(), WikiPage.updated_at.desc(), WikiPage.id)
                .limit(6)
            )
        )

    async def _generate(
        self,
        session: AsyncSession,
        *,
        actor: str,
        topic: str,
        course: str,
        language: UserLanguage,
        evidence_by_id: dict[str, ResolvedEvidence],
    ) -> str:
        evidence_payload = [
            {
                "evidence_id": evidence_id,
                "source_title": item.source.title if item.source is not None else "",
                "source_kind": item.source.kind if item.source is not None else "",
                "page": item.page,
                "quote": item.quote,
            }
            for evidence_id, item in evidence_by_id.items()
        ]
        user_payload = {
            "course": course,
            "topic": topic,
            "language": language,
            "language_name": LANGUAGE_NAMES[language],
            "evidence": evidence_payload,
        }
        payload = {
            "model": self.settings.chat_model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": (
                        "Draft one concept page from this approved evidence. "
                        "Write the title and claims in "
                        f"{LANGUAGE_NAMES[language]}. Cite evidence by evidence_id. "
                        "Keep quoted evidence and technical terms in their original "
                        "language.\n\n"
                        + json.dumps(user_payload, ensure_ascii=False, sort_keys=True)
                    ),
                },
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": DRAFT_SCHEMA_NAME,
                    "strict": True,
                    "schema": DRAFT_SCHEMA,
                },
            },
            "temperature": 0.2,
            "max_tokens": 2048,
        }
        headers: dict[str, str] = {}
        if self.settings.router_api_key is not None:
            headers["Authorization"] = f"Bearer {self.settings.router_api_key.get_secret_value()}"
        started = time.perf_counter()
        try:
            async with httpx.AsyncClient(
                timeout=self.settings.drafting_timeout_seconds,
                transport=self.http_transport,
            ) as client:
                response = await client.post(
                    f"{self.settings.router_url}/chat/completions",
                    json=payload,
                    headers=headers,
                )
        except httpx.TimeoutException as exc:
            raise DraftingError(
                "drafting.router_timeout",
                "9Router did not answer the drafting request within "
                f"{self.settings.drafting_timeout_seconds:g} s. The draft request was "
                "saved; retry when the router is responsive.",
                status_code=502,
                details={"timeout_seconds": self.settings.drafting_timeout_seconds},
            ) from exc
        except httpx.HTTPError as exc:
            raise DraftingError(
                "drafting.router_unreachable",
                f"9Router is unreachable at {self.settings.router_url}. The draft "
                "request was saved; retry when the router is available.",
                status_code=502,
                details={"router_url": self.settings.router_url},
            ) from exc

        if response.status_code in {401, 403}:
            raise DraftingError(
                "drafting.router_auth_failed",
                f"9Router rejected the API key (HTTP {response.status_code}). Check "
                "ATLAS_ROUTER_API_KEY, then recreate the study service.",
                status_code=502,
                details={"http_status": response.status_code},
            )
        if response.status_code >= 400:
            detail = self._error_detail(response)
            raise DraftingError(
                "drafting.router_error",
                f"The drafting call failed (HTTP {response.status_code}). The draft "
                "request was saved; retry when the router is healthy.",
                status_code=502,
                details={
                    "http_status": response.status_code,
                    "technical_detail": detail,
                },
            )

        try:
            body = response.json()
        except ValueError as exc:
            raise DraftingError(
                "drafting.invalid_response",
                "9Router returned a non-JSON drafting response. The draft request was "
                "saved; retry with a model that supports structured JSON.",
                status_code=502,
            ) from exc
        try:
            await record_response_usage(
                session,
                body=body,
                actor=actor,
                task="drafting.generate",
                fallback_model=self.settings.chat_model,
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        except Exception:  # pragma: no cover - accounting must not lose the draft
            logger.exception("drafting usage recording failed")
        choices = body.get("choices") if isinstance(body, dict) else None
        if not isinstance(choices, list) or not choices:
            raise DraftingError(
                "drafting.invalid_response",
                "9Router returned no drafting choices. The draft request was saved; "
                "retry with a model that supports structured JSON.",
                status_code=502,
            )
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise DraftingError(
                "drafting.invalid_response",
                "9Router returned no drafting content. The draft request was saved; "
                "retry with a model that supports structured JSON.",
                status_code=502,
            )
        return content

    def _parse_draft(
        self,
        content: str,
        evidence_by_id: dict[str, ResolvedEvidence],
    ) -> tuple[str, list[_Claim], list[str], list[str]]:
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError as exc:
            raise DraftingError(
                "drafting.invalid_response",
                "The model returned drafting content that is not valid JSON. The draft "
                "request was saved; retry with a model that supports strict JSON.",
                status_code=502,
            ) from exc
        if not isinstance(parsed, dict):
            raise DraftingError(
                "drafting.invalid_response",
                "The model returned a drafting response with the wrong shape. The draft "
                "request was saved; retry with a model that supports strict JSON.",
                status_code=502,
            )

        title = parsed.get("title")
        if not isinstance(title, str):
            raise DraftingError(
                "drafting.invalid_response",
                "The model returned an invalid concept title. The draft request was "
                "saved; retry with a model that supports strict JSON.",
                status_code=502,
            )
        clean_title = " ".join(title.split())
        if not clean_title or len(clean_title) > 300:
            raise DraftingError(
                "drafting.invalid_response",
                "The model returned an invalid concept title. The draft request was "
                "saved; retry with a model that supports strict JSON.",
                status_code=502,
            )

        raw_claims = parsed.get("claims")
        errors: list[dict[str, Any]] = []
        claims: list[_Claim] = []
        if not isinstance(raw_claims, list) or not raw_claims:
            errors.append(
                {
                    "code": "drafting.citations.no_claims",
                    "message": "The model returned no claims.",
                }
            )
            raw_claims = []
        for index, raw_claim in enumerate(raw_claims):
            if not isinstance(raw_claim, dict):
                errors.append(
                    {
                        "code": "drafting.citations.invalid_claim",
                        "claim": index,
                        "message": "A claim was not an object.",
                    }
                )
                continue
            text = raw_claim.get("text")
            ids = raw_claim.get("evidence_ids")
            if not isinstance(text, str) or not text.strip():
                errors.append(
                    {
                        "code": "drafting.citations.invalid_claim",
                        "claim": index,
                        "message": "A claim had no text.",
                    }
                )
                continue
            if not isinstance(ids, list) or not all(isinstance(item, str) for item in ids):
                errors.append(
                    {
                        "code": "drafting.citations.missing_evidence",
                        "claim": index,
                        "message": "A claim had no evidence list.",
                    }
                )
                continue
            clean_ids = list(dict.fromkeys(item.strip() for item in ids if item.strip()))
            if not clean_ids:
                errors.append(
                    {
                        "code": "drafting.citations.missing_evidence",
                        "claim": index,
                        "message": "A claim did not cite any evidence.",
                    }
                )
                continue
            unknown = [item for item in clean_ids if item not in evidence_by_id]
            if unknown:
                errors.append(
                    {
                        "code": "drafting.citations.unknown_evidence",
                        "claim": index,
                        "evidence_ids": unknown,
                        "message": "A claim cited evidence outside the supplied set.",
                    }
                )
                continue
            claims.append(_Claim(text=" ".join(text.split()), evidence_ids=clean_ids))

        if errors:
            raise DraftingError(
                "drafting.citations_invalid",
                "The model's claims did not carry valid evidence citations. "
                "The draft was rejected before entering review.",
                status_code=422,
                details={"citation_errors": errors},
            )

        concepts = self._string_list(parsed.get("concepts"))
        tags = self._string_list(parsed.get("tags"))
        return clean_title, claims, concepts, tags

    @staticmethod
    def _string_list(value: object) -> list[str]:
        if not isinstance(value, list):
            return []
        return [item.strip() for item in value if isinstance(item, str) and item.strip()]

    def _render_body(
        self,
        title: str,
        claims: list[_Claim],
        evidence_by_id: dict[str, ResolvedEvidence],
    ) -> str:
        order = list(
            dict.fromkeys(evidence_id for claim in claims for evidence_id in claim.evidence_ids)
        )
        numbers = {evidence_id: index for index, evidence_id in enumerate(order, start=1)}
        lines = [f"# {title}", ""]
        for claim in claims:
            markers = " ".join(f"[{numbers[evidence_id]}]" for evidence_id in claim.evidence_ids)
            lines.append(f"- {claim.text} {markers}".rstrip())
        lines.extend(["", "## Sources", ""])
        for evidence_id in order:
            item = evidence_by_id[evidence_id]
            source_title = item.source.title if item.source is not None else "Source"
            quote_lines = item.quote.splitlines() or [item.quote]
            lines.extend(f"> {line}" for line in quote_lines)
            lines.extend(
                [
                    ">",
                    f"> *{source_title}*, page {item.page}. [View source]({item.citation_anchor})",
                    "",
                ]
            )
        return "\n".join(lines).strip()

    @staticmethod
    def _origin(evidence: list[ResolvedEvidence]) -> str:
        origins = {
            "external" if item.source is not None and item.source.kind == "external" else "official"
            for item in evidence
        }
        if len(origins) > 1:
            return "mixed"
        return next(iter(origins), "ai")

    @staticmethod
    def _normalize_concepts(concepts: list[str], course: str, fallback: str) -> list[str]:
        normalized: list[str] = []
        for concept in concepts:
            match = PAGE_ID_RE.fullmatch(concept)
            if match is not None and match.group("type") in (
                "concept",
                "synthesis",
                "report",
                "note",
            ):
                normalized.append(concept)
            else:
                normalized.append(f"{course}.concept.{slugify(concept)}")
        if not normalized:
            normalized.append(f"{course}.concept.{slugify(fallback)}")
        return list(dict.fromkeys(normalized))

    @staticmethod
    def _normalize_tags(tags: list[str]) -> list[str]:
        normalized = list(dict.fromkeys(tag.strip() for tag in tags if tag.strip()))
        return normalized or ["concept"]

    async def _save_failed_draft(
        self,
        session: AsyncSession,
        *,
        actor: str,
        course: str,
        topic: str,
        language: UserLanguage,
        language_source: LanguageSource,
        error: DraftingError,
        exam_critical: bool,
    ) -> WikiPageRecord:
        body = (
            f"# {topic}\n\n"
            f"{FAILED_DRAFT_BODY[language]}\n\n"
            f"> {error.message}\n\n"
            f"{FAILED_DRAFT_FOOTER[language]}"
        )
        page, _lint, _commit = await self.wiki.create_draft_page(
            session,
            actor=actor,
            course=course,
            page_type="concept",
            title=topic,
            body=body,
            origin="ai",
            ai_generated=True,
            sources=[],
            concepts=[f"{course}.concept.{slugify(topic)}"],
            tags=["ai", "draft"],
            exam_critical=exam_critical,
            extra_frontmatter={
                "drafting": {
                    "topic": topic,
                    "language": language,
                    "language_source": language_source,
                    "model": self.settings.chat_model,
                    "requested_at": isoformat(utcnow()),
                    "status": "failed",
                    "error_code": error.code,
                },
                "drafting_error": error.code,
                "citation_required": True,
            },
        )
        return page

    @staticmethod
    def _error_detail(response: httpx.Response) -> str:
        try:
            body = response.json()
        except ValueError:
            body = None
        if isinstance(body, dict):
            error = body.get("error")
            if isinstance(error, dict):
                message = error.get("message")
                if isinstance(message, str) and message.strip():
                    return message.strip()[:300]
            if isinstance(error, str) and error.strip():
                return error.strip()[:300]
        text = response.text.strip()
        return text[:300] if text else "no detail"


__all__ = [
    "DRAFT_SCHEMA",
    "DRAFT_SCHEMA_NAME",
    "ConceptDraft",
    "DraftingError",
    "DraftingService",
    "detect_language",
    "resolve_request_language",
]
