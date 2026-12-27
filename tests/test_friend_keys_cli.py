from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from atlas.cli import (
    create_friend_key_cli,
    list_friend_keys_cli,
    main,
    revoke_friend_key_cli,
    show_friend_key_cli,
    update_friend_key_cli,
)
from atlas.db import Database
from atlas.friend_keys import resolve_friend_key
from atlas.models import AuditLog
from atlas.security import Security


def test_cli_exposes_friend_key_commands(capsys: pytest.CaptureFixture[str]) -> None:
    for command in (
        "friend-key-create",
        "friend-key-list",
        "friend-key-show",
        "friend-key-update",
        "friend-key-revoke",
    ):
        with pytest.raises(SystemExit) as exit_info:
            main([command, "--help"])
        assert exit_info.value.code == 0
        output = capsys.readouterr().out
        assert "friend" in output.lower()


def test_main_dispatches_friend_key_create(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: dict[str, object] = {}

    async def fake_create(settings, **kwargs) -> int:
        calls.update(kwargs)
        return 0

    monkeypatch.setattr("atlas.cli.get_settings", lambda: object())
    monkeypatch.setattr("atlas.cli.create_friend_key_cli", fake_create)

    with pytest.raises(SystemExit) as exit_info:
        main(
            [
                "friend-key-create",
                "--label",
                "Alice laptop",
                "--course",
                "ada",
                "--course",
                "euler",
                "--expires-at",
                "2030-01-01T00:00:00Z",
                "--note",
                "Study group",
                "--json",
            ]
        )

    assert exit_info.value.code == 0
    assert calls["label"] == "Alice laptop"
    assert calls["courses"] == ["ada", "euler"]
    assert calls["all_courses"] is False
    assert calls["expires_at"] == "2030-01-01T00:00:00Z"
    assert calls["note"] == "Study group"
    assert calls["as_json"] is True


async def test_cli_create_shows_secret_once_and_list_masks_it(
    settings,
    database: Database,
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = await create_friend_key_cli(
        settings,
        label="Alice laptop",
        courses=["euler", "ada"],
        expires_at="2030-01-01T00:00:00Z",
        note="Study group laptop",
        db=database,
    )
    assert code == 0
    output = capsys.readouterr().out
    assert "Alice laptop" in output
    assert "Courses: ada, euler" in output
    assert "2030-01-01T00:00:00Z" in output
    assert "Secret (shown once): atlas_fk_" in output
    secret = output.split("Secret (shown once): ", 1)[1].strip()
    assert len(secret) >= 40

    listed = await list_friend_keys_cli(settings, db=database)
    assert listed == 0
    list_output = capsys.readouterr().out
    assert secret not in list_output
    assert "status=active" in list_output
    assert "secret=atlas_fk_" in list_output
    assert "••••" in list_output

    shown = await show_friend_key_cli(
        settings,
        (await list_friend_keys_cli_json(settings, database))[0]["id"],
        db=database,
    )
    assert shown == 0
    shown_output = capsys.readouterr().out
    assert secret not in shown_output
    assert "Alice laptop" in shown_output


async def list_friend_keys_cli_json(settings, database: Database) -> list[dict[str, object]]:
    from atlas.friend_keys import friend_key_dict, list_friend_keys

    async with database.session() as session:
        rows = await list_friend_keys(session)
    return [friend_key_dict(row) for row in rows]


async def test_cli_create_json_includes_secret_and_all_courses(
    settings,
    database: Database,
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = await create_friend_key_cli(
        settings,
        label="All courses",
        courses=[],
        all_courses=True,
        as_json=True,
        db=database,
    )
    assert code == 0
    body = json.loads(capsys.readouterr().out)
    assert body["label"] == "All courses"
    assert body["course_scopes"] == [
        "ada",
        "euler",
        "turing",
        "codd",
        "shannon",
        "berners",
    ]
    assert body["secret"].startswith("atlas_fk_")
    assert body["status"] == "active"
    assert body["secret_masked"] != body["secret"]

    listed = await list_friend_keys_cli(settings, as_json=True, db=database)
    assert listed == 0
    items = json.loads(capsys.readouterr().out)
    assert len(items) == 1
    assert "secret" not in items[0]
    assert items[0]["id"] == body["id"]
    assert body["secret"] not in json.dumps(items)


async def test_cli_create_errors_are_reported_without_a_secret(
    settings,
    database: Database,
    capsys: pytest.CaptureFixture[str],
) -> None:
    missing_courses = await create_friend_key_cli(
        settings,
        label="No courses",
        courses=[],
        db=database,
    )
    assert missing_courses == 1
    captured = capsys.readouterr()
    assert "friend_key.invalid_courses" in captured.err
    assert captured.out == ""

    bad_label = await create_friend_key_cli(
        settings,
        label="   ",
        courses=["ada"],
        db=database,
    )
    assert bad_label == 1
    captured = capsys.readouterr()
    assert "friend_key.invalid_label" in captured.err

    bad_expiry = await create_friend_key_cli(
        settings,
        label="Bad expiry",
        courses=["ada"],
        expires_at="tomorrow",
        db=database,
    )
    assert bad_expiry == 1
    captured = capsys.readouterr()
    assert "friend_key.invalid_expiry" in captured.err


async def test_cli_update_edits_fields_and_clears_optional_fields(
    settings,
    database: Database,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert (
        await create_friend_key_cli(
            settings,
            label="Initial",
            courses=["ada"],
            expires_at=(datetime.now(UTC) + timedelta(days=10)).isoformat(),
            note="Initial note",
            as_json=True,
            db=database,
        )
        == 0
    )
    created = json.loads(capsys.readouterr().out)
    key_id = created["id"]
    secret = created["secret"]

    code = await update_friend_key_cli(
        settings,
        key_id,
        label="Updated",
        courses=["shannon"],
        expires_at="2031-02-03T04:05:06Z",
        note="Updated note",
        as_json=True,
        db=database,
    )
    assert code == 0
    body = json.loads(capsys.readouterr().out)
    assert body["id"] == key_id
    assert body["label"] == "Updated"
    assert body["course_scopes"] == ["shannon"]
    assert body["expires_at"] == "2031-02-03T04:05:06Z"
    assert body["note"] == "Updated note"
    assert "secret" not in body
    assert secret not in json.dumps(body)

    cleared = await update_friend_key_cli(
        settings,
        key_id,
        clear_expiry=True,
        clear_note=True,
        db=database,
    )
    assert cleared == 0
    plain = capsys.readouterr().out
    assert secret not in plain
    assert "Expires at: -" in plain
    assert "Note: -" in plain
    assert "Updated" in plain

    all_courses = await update_friend_key_cli(
        settings,
        key_id,
        all_courses=True,
        as_json=True,
        db=database,
    )
    assert all_courses == 0
    updated = json.loads(capsys.readouterr().out)
    assert updated["course_scopes"] == [
        "ada",
        "euler",
        "turing",
        "codd",
        "shannon",
        "berners",
    ]

    async with database.session() as session:
        rows = list(
            await session.scalars(
                select(AuditLog)
                .where(AuditLog.target_type == "friend_api_key")
                .order_by(AuditLog.id)
            )
        )
    assert [row.action for row in rows] == [
        "friend_key.create",
        "friend_key.update",
        "friend_key.update",
        "friend_key.update",
    ]
    assert {row.actor for row in rows} == {settings.admin_username}
    assert [row.details.get("source") for row in rows] == ["cli", "cli", "cli", "cli"]
    assert secret not in " ".join(str(row.details) for row in rows)
    assert Security.token_hash(secret) not in " ".join(str(row.details) for row in rows)


async def test_cli_update_rejects_conflicting_or_empty_changes(
    settings,
    database: Database,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert (
        await create_friend_key_cli(
            settings,
            label="Target",
            courses=["ada"],
            as_json=True,
            db=database,
        )
        == 0
    )
    created = json.loads(capsys.readouterr().out)
    key_id = created["id"]

    empty = await update_friend_key_cli(settings, key_id, db=database)
    assert empty == 1
    assert "No friend key changes" in capsys.readouterr().err

    conflict = await update_friend_key_cli(
        settings,
        key_id,
        expires_at="2030-01-01T00:00:00Z",
        clear_expiry=True,
        db=database,
    )
    assert conflict == 1
    assert "--clear-expiry" in capsys.readouterr().err

    note_conflict = await update_friend_key_cli(
        settings,
        key_id,
        note="x",
        clear_note=True,
        db=database,
    )
    assert note_conflict == 1
    assert "--clear-note" in capsys.readouterr().err

    invalid_scope = await update_friend_key_cli(
        settings,
        key_id,
        courses=[],
        all_courses=False,
        db=database,
    )
    assert invalid_scope == 1
    assert "friend_key.invalid_courses" in capsys.readouterr().err

    all_courses = await update_friend_key_cli(
        settings,
        key_id,
        courses=["all"],
        db=database,
    )
    assert all_courses == 0
    capsys.readouterr()

    missing = await update_friend_key_cli(
        settings,
        "00000000-0000-0000-0000-000000000000",
        label="Nope",
        db=database,
    )
    assert missing == 1
    assert "friend_key.not_found" in capsys.readouterr().err


async def test_cli_revoke_is_immediate_audited_and_blocks_use(
    settings,
    database: Database,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert (
        await create_friend_key_cli(
            settings,
            label="Revocable",
            courses=["turing"],
            as_json=True,
            db=database,
        )
        == 0
    )
    created = json.loads(capsys.readouterr().out)
    key_id = created["id"]
    secret = created["secret"]

    async with database.session() as session:
        assert await resolve_friend_key(session, secret, touch=False) is not None

    code = await revoke_friend_key_cli(settings, key_id, as_json=True, db=database)
    assert code == 0
    body = json.loads(capsys.readouterr().out)
    assert body["status"] == "revoked"
    assert body["revoked_at"] is not None
    assert "secret" not in body
    assert secret not in json.dumps(body)

    async with database.session() as session:
        assert await resolve_friend_key(session, secret) is None

    update = await update_friend_key_cli(
        settings,
        key_id,
        label="Too late",
        db=database,
    )
    assert update == 1
    assert "friend_key.revoked" in capsys.readouterr().err

    again = await revoke_friend_key_cli(settings, key_id, db=database)
    assert again == 0
    plain = capsys.readouterr().out
    assert "Status: revoked" in plain
    assert secret not in plain

    missing = await revoke_friend_key_cli(settings, "missing", db=database)
    assert missing == 1
    assert "friend_key.not_found" in capsys.readouterr().err
