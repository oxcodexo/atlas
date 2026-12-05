from __future__ import annotations

import json

import pytest

from atlas.cli import main, run_doctor_cli
from atlas.db import Database
from tests.conftest import FakeUpstream


def test_cli_exposes_the_doctor_command(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["doctor", "--help"])

    assert exit_info.value.code == 0
    assert "model doctor" in capsys.readouterr().out


def test_main_dispatches_the_doctor_command(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: dict[str, object] = {}

    async def fake_run(settings, *, as_json: bool = False) -> int:
        calls["as_json"] = as_json
        return 0

    monkeypatch.setattr("atlas.cli.get_settings", lambda: object())
    monkeypatch.setattr("atlas.cli.run_doctor_cli", fake_run)

    with pytest.raises(SystemExit) as exit_info:
        main(["doctor", "--json"])

    assert exit_info.value.code == 0
    assert calls["as_json"] is True


async def test_cli_doctor_prints_each_check_and_the_pinned_dimension(
    settings,
    database: Database,
    fake_upstream: FakeUpstream,
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = await run_doctor_cli(
        settings,
        db=database,
        http_transport=fake_upstream.transport,
    )

    assert code == 0
    output = capsys.readouterr().out
    assert "Diagnostic des modèles ATLAS" in output
    assert "Chat" in output
    assert "Appel d'outil" in output
    assert "JSON strict" in output
    assert "Embeddings" in output
    assert "Dimension" in output
    assert "RÉUSSI" in output
    assert "Dimension épinglée : 3" in output
    assert "Résultat : réussi" in output


async def test_cli_doctor_exits_non_zero_and_explains_a_failure(
    settings,
    database: Database,
    fake_upstream: FakeUpstream,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_upstream.tool_mode = "missing"

    code = await run_doctor_cli(
        settings,
        db=database,
        http_transport=fake_upstream.transport,
    )

    assert code == 1
    output = capsys.readouterr().out
    assert "ÉCHEC" in output
    assert "tool calling" in output
    assert "Aucune configuration épinglée" in output
    assert "Résultat : échec" in output


async def test_cli_doctor_can_emit_json_for_scripts(
    settings,
    database: Database,
    fake_upstream: FakeUpstream,
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = await run_doctor_cli(
        settings,
        as_json=True,
        db=database,
        http_transport=fake_upstream.transport,
    )

    assert code == 0
    body = json.loads(capsys.readouterr().out)
    assert body["run"]["status"] == "passed"
    assert body["pinned"]["embedding_dimension"] == 3
