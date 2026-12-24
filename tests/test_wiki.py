from __future__ import annotations

import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import yaml

from atlas.wiki import validate_frontmatter
from tests.test_sources import authenticate


def git(wiki_dir: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=wiki_dir,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def read_frontmatter(path: Path) -> tuple[dict, str]:
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---\n")
    _, raw, body = text.split("---\n", 2)
    return yaml.safe_load(raw), body.lstrip("\n")


async def create_note(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    *,
    title: str = "Recursion notes",
    body: str = "A recursive function calls itself.",
    course: str = "ada",
    tags: list[str] | None = None,
    concepts: list[str] | None = None,
) -> httpx.Response:
    return await client.post(
        "/api/wiki/notes",
        json={
            "course": course,
            "title": title,
            "body": body,
            "tags": tags or ["python"],
            "concepts": concepts or [],
        },
        headers=headers,
    )


def test_prerequisites_are_limited_to_concept_pages_and_cannot_point_to_self() -> None:
    base = {
        "schema": "atlas/wiki/v1",
        "id": "ada.concept.recursion",
        "course": "ada",
        "type": "concept",
        "title": "Recursion",
        "origin": "student",
        "ai_generated": False,
        "status": "draft",
        "sources": [],
        "concepts": [],
        "tags": [],
    }

    errors = validate_frontmatter({**base, "prerequisites": ["ada.concept.recursion"]})
    assert "prerequisites[0] cannot reference the page itself" in errors

    note = {
        **base,
        "id": "ada.note.recursion",
        "type": "note",
        "prerequisites": ["ada.concept.functions"],
    }
    errors = validate_frontmatter(note)
    assert "prerequisites are only allowed on concept pages" in errors


def test_frontmatter_aliases_are_an_optional_list_of_strings() -> None:
    base = {
        "schema": "atlas/wiki/v1",
        "id": "ada.source.structures",
        "course": "ada",
        "type": "source",
        "title": "Structures",
        "origin": "official",
        "ai_generated": False,
        "status": "approved",
        "sources": [],
        "concepts": [],
        "tags": [],
    }

    assert validate_frontmatter({**base, "aliases": ["ada.source.old", "ada/sources/old.md"]}) == []
    assert "aliases must be a list of strings" in validate_frontmatter(
        {**base, "aliases": "ada.source.old"}
    )
    assert "aliases must be a list of strings" in validate_frontmatter({**base, "aliases": [1]})
    assert "aliases must be a list of strings" in validate_frontmatter({**base, "aliases": [""]})


async def test_creating_a_student_note_writes_frontmatter_indexes_and_a_git_commit(
    client: httpx.AsyncClient, login, settings
) -> None:
    headers = await authenticate(client, login)

    response = await create_note(client, headers)
    assert response.status_code == 201, response.text
    body = response.json()
    page = body["page"]

    assert page["id"] == "ada.note.recursion-notes"
    assert page["course"] == "ada"
    assert page["type"] == "note"
    assert page["title"] == "Recursion notes"
    assert page["origin"] == "student"
    assert page["ai_generated"] is False
    assert page["status"] == "draft"
    assert page["editable"] is True
    assert page["path"] == "ada/notes/recursion-notes.md"
    assert page["body"] == "A recursive function calls itself."
    assert page["tags"] == ["python"]
    assert page["reviewed_by"] is None
    assert page["reviewed_at"] is None
    assert body["lint"]["findings"]
    assert {finding["code"] for finding in body["lint"]["findings"]} >= {"wiki.lint.orphan"}

    wiki_dir = settings.wiki_dir
    page_path = wiki_dir / page["path"]
    assert page_path.is_file()
    frontmatter, markdown = read_frontmatter(page_path)
    assert frontmatter["schema"] == "atlas/wiki/v1"
    assert frontmatter["id"] == page["id"]
    assert frontmatter["course"] == "ada"
    assert frontmatter["type"] == "note"
    assert frontmatter["origin"] == "student"
    assert frontmatter["ai_generated"] is False
    assert frontmatter["status"] == "draft"
    assert frontmatter["tags"] == ["python"]
    assert markdown.strip() == "A recursive function calls itself."

    for generated in ("index.md", "schema.md", "write-log.md", "ada/index.md"):
        assert (wiki_dir / generated).is_file(), generated
    root_index = (wiki_dir / "index.md").read_text(encoding="utf-8")
    assert "Recursion notes" not in root_index
    assert "[ADA]" in root_index or "Python Programming" in root_index
    course_index = (wiki_dir / "ada/index.md").read_text(encoding="utf-8")
    assert "Recursion notes" in course_index
    assert "draft" in course_index.lower()
    write_log = (wiki_dir / "write-log.md").read_text(encoding="utf-8")
    assert "pending" in write_log
    assert page["id"] in write_log

    last_commit = git(wiki_dir, "log", "-1", "--format=%H%x1f%an%x1f%s%x1f%b")
    commit_hash, author, subject, commit_body = last_commit.split("\x1f")
    assert len(commit_hash.strip()) == 40
    assert author == "student"
    assert "ada.note.recursion-notes" in subject
    assert "draft" in subject
    assert "Wiki-Actor: student" in commit_body
    assert "Wiki-Page: ada.note.recursion-notes" in commit_body
    assert "Wiki-Status: draft" in commit_body


async def test_note_titles_create_distinct_slugs(
    client: httpx.AsyncClient, login, settings
) -> None:
    headers = await authenticate(client, login)

    first = (await create_note(client, headers)).json()["page"]
    second = (await create_note(client, headers)).json()["page"]

    assert first["id"] != second["id"]
    assert second["id"] == "ada.note.recursion-notes-2"
    assert (settings.wiki_dir / second["path"]).is_file()


async def test_blank_titles_are_rejected_before_writing(
    client: httpx.AsyncClient, login, settings
) -> None:
    headers = await authenticate(client, login)

    response = await create_note(client, headers, title="   ")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "wiki.invalid_page"
    assert not (settings.wiki_dir / "ada" / "notes").exists()

    created = (await create_note(client, headers)).json()["page"]
    update = await client.put(
        f"/api/wiki/pages/{created['id']}",
        json={"title": "   "},
        headers=headers,
    )
    assert update.status_code == 422
    page = (await client.get(f"/api/wiki/pages/{created['id']}")).json()["page"]
    assert page["title"] == "Recursion notes"


async def test_updating_a_note_commits_and_history_can_revert(
    client: httpx.AsyncClient, login, settings
) -> None:
    headers = await authenticate(client, login)
    created = (await create_note(client, headers)).json()["page"]
    page_id = created["id"]

    updated = await client.put(
        f"/api/wiki/pages/{page_id}",
        json={
            "title": "Recursion notes, revised",
            "body": "A revised explanation.",
            "tags": ["python", "revised"],
        },
        headers=headers,
    )
    assert updated.status_code == 200, updated.text
    page = updated.json()["page"]
    assert page["title"] == "Recursion notes, revised"
    assert page["body"] == "A revised explanation."
    assert page["tags"] == ["python", "revised"]
    assert page["path"] == created["path"]

    history = await client.get(f"/api/wiki/pages/{page_id}/history")
    assert history.status_code == 200
    items = history.json()["items"]
    assert len(items) >= 2
    page_commits = [item for item in items if item["action"] in {"create", "update"}]
    assert [item["action"] for item in page_commits[:2]] == ["update", "create"]
    original_commit = page_commits[1]["commit"]

    reverted = await client.post(
        f"/api/wiki/pages/{page_id}/revert",
        json={"commit": original_commit},
        headers=headers,
    )
    assert reverted.status_code == 200, reverted.text
    restored = reverted.json()["page"]
    assert restored["title"] == "Recursion notes"
    assert restored["body"] == "A recursive function calls itself."
    assert restored["status"] == "draft"

    latest = git(settings.wiki_dir, "log", "-1", "--format=%s")
    assert "revert" in latest.lower()
    assert page_id in latest


async def test_lint_reports_broken_links_missing_evidence_orphans_and_stale_drafts(
    client: httpx.AsyncClient, login, settings
) -> None:
    headers = await authenticate(client, login)
    linked = (
        await create_note(
            client,
            headers,
            title="Linked target",
            body="Target body.",
        )
    ).json()["page"]
    broken_response = await create_note(
        client,
        headers,
        title="Broken link note",
        body=f"See [[{linked['id']}]] and [[ada.concept.does-not-exist]].",
    )
    broken = broken_response.json()["page"]
    assert broken
    write_lint_codes = {finding["code"] for finding in broken_response.json()["lint"]["findings"]}
    assert "wiki.lint.broken_link" in write_lint_codes

    _write_page(
        settings.wiki_dir,
        course="ada",
        page_type="concept",
        slug="uncited",
        title="Uncited concept",
        body="A concept without evidence.",
        sources=[],
    )
    _write_page(
        settings.wiki_dir,
        course="ada",
        page_type="note",
        slug="stale",
        title="Stale draft",
        body="Old draft.",
        updated_at=datetime.now(UTC) - timedelta(days=90),
    )
    invalid = settings.wiki_dir / "ada" / "notes" / "invalid.md"
    invalid.write_text("---\nnot: [valid\n---\nBody\n", encoding="utf-8")

    lint = await client.get("/api/wiki/lint")
    assert lint.status_code == 200, lint.text
    report = lint.json()
    codes = {finding["code"] for finding in report["findings"]}
    assert {
        "wiki.lint.broken_link",
        "wiki.lint.missing_evidence",
        "wiki.lint.orphan",
        "wiki.lint.stale_draft",
        "wiki.lint.invalid_frontmatter",
    } <= codes

    broken_links = [
        finding for finding in report["findings"] if finding["code"] == "wiki.lint.broken_link"
    ]
    assert any(
        "ada.concept.does-not-exist" in finding["details"]["target"] for finding in broken_links
    )
    assert not any(finding["details"].get("target") == linked["id"] for finding in broken_links)

    assert report["counts"]["error"] >= 1
    assert report["counts"]["warning"] >= 1


async def test_wiki_page_links_resolve_for_in_app_navigation(
    client: httpx.AsyncClient, login
) -> None:
    headers = await authenticate(client, login)
    linked = (
        await create_note(client, headers, title="Linked target", body="Target body.")
    ).json()["page"]
    source = (
        await create_note(
            client,
            headers,
            title="Source note",
            body=f"See [[{linked['id']}]] or [relative](linked-target.md).",
        )
    ).json()["page"]

    page = (await client.get(f"/api/wiki/pages/{source['id']}")).json()["page"]
    assert page["links"] == {
        linked["id"]: linked["id"],
        "linked-target.md": linked["id"],
    }


async def test_non_note_drafts_can_be_approved_but_not_edited_or_reverted(
    client: httpx.AsyncClient, login, settings
) -> None:
    headers = await authenticate(client, login)
    evidence = [
        {
            "source_id": "ada-s04",
            "page": 12,
            "quote": "Une fonction récursive s'appelle elle-même.",
            "bbox": [0.12, 0.34, 0.88, 0.56],
        }
    ]
    _write_page(
        settings.wiki_dir,
        course="ada",
        page_type="concept",
        slug="recursion",
        title="Recursion",
        body="A recursive function calls itself.",
        sources=evidence,
        ai_generated=False,
    )
    assert (await client.post("/api/wiki/reindex", headers=headers)).status_code == 200

    update = await client.put(
        "/api/wiki/pages/ada.concept.recursion",
        json={"body": "An editor overwrite."},
        headers=headers,
    )
    assert update.status_code == 403
    assert update.json()["error"]["code"] == "wiki.page_not_editable"

    revert = await client.post(
        "/api/wiki/pages/ada.concept.recursion/revert",
        json={"commit": "deadbeef"},
        headers=headers,
    )
    assert revert.status_code == 403
    assert revert.json()["error"]["code"] == "wiki.page_not_editable"

    approved = await client.post(
        "/api/wiki/pages/ada.concept.recursion/approve",
        headers=headers,
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["page"]["status"] == "approved"
    assert approved.json()["page"]["editable"] is False


async def test_wiki_search_ranks_approved_pages_above_drafts(
    client: httpx.AsyncClient, login
) -> None:
    headers = await authenticate(client, login)
    draft = (
        await create_note(
            client,
            headers,
            title="Recursion draft",
            body="Recursion is a core technique.",
            course="ada",
        )
    ).json()["page"]
    approved_source = (
        await create_note(
            client,
            headers,
            title="Recursion approved",
            body="Recursion appears in the official slides.",
            course="ada",
        )
    ).json()["page"]

    approved = await client.post(
        f"/api/wiki/pages/{approved_source['id']}/approve",
        headers=headers,
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["page"]["status"] == "approved"
    assert approved.json()["page"]["reviewed_by"] == "student"

    results = await client.get(
        "/api/wiki/pages",
        params={"q": "recursion", "course": "ada"},
    )
    assert results.status_code == 200, results.text
    items = results.json()["items"]
    assert [item["id"] for item in items][:2] == [
        approved_source["id"],
        draft["id"],
    ]
    assert items[0]["status"] == "approved"
    assert items[0]["origin"] == "student"
    assert items[0]["score"] > items[1]["score"]
    assert "recursion" in items[0]["snippet"].lower()

    filtered = await client.get("/api/wiki/pages", params={"status": "draft"})
    assert {item["id"] for item in filtered.json()["items"]} == {draft["id"]}

    by_type = await client.get("/api/wiki/pages", params={"type": "note"})
    assert {item["id"] for item in by_type.json()["items"]} == {
        approved_source["id"],
        draft["id"],
    }
    combined = await client.get(
        "/api/wiki/pages",
        params={"course": "ada", "type": "note", "status": "approved"},
    )
    assert [item["id"] for item in combined.json()["items"]] == [approved_source["id"]]


async def test_approved_pages_reject_direct_edits_and_reverts(
    client: httpx.AsyncClient, login
) -> None:
    headers = await authenticate(client, login)
    created = (await create_note(client, headers)).json()["page"]
    page_id = created["id"]

    approved = await client.post(
        f"/api/wiki/pages/{page_id}/approve",
        headers=headers,
    )
    assert approved.status_code == 200
    assert approved.json()["page"]["status"] == "approved"
    assert approved.json()["page"]["editable"] is False
    assert approved.json()["page"]["reviewed_at"]

    update = await client.put(
        f"/api/wiki/pages/{page_id}",
        json={"body": "A silent overwrite."},
        headers=headers,
    )
    assert update.status_code == 409
    assert update.json()["error"]["code"] == "wiki.page_locked"

    history = await client.get(f"/api/wiki/pages/{page_id}/history")
    create_commit = next(
        item["commit"] for item in history.json()["items"] if item["action"] == "create"
    )
    revert = await client.post(
        f"/api/wiki/pages/{page_id}/revert",
        json={"commit": create_commit},
        headers=headers,
    )
    assert revert.status_code == 409
    assert revert.json()["error"]["code"] == "wiki.page_locked"

    page = (await client.get(f"/api/wiki/pages/{page_id}")).json()["page"]
    assert page["body"] == "A recursive function calls itself."
    assert page["status"] == "approved"


async def test_all_wiki_collections_are_course_namespaced_and_reindexable(
    client: httpx.AsyncClient, login, settings
) -> None:
    headers = await authenticate(client, login)
    evidence = [
        {
            "source_id": "ada-s04",
            "page": 12,
            "quote": "Une fonction récursive s'appelle elle-même.",
            "bbox": [0.12, 0.34, 0.88, 0.56],
        }
    ]
    expected = {}
    for page_type in ("concept", "source", "synthesis", "report", "note"):
        path = _write_page(
            settings.wiki_dir,
            course="ada",
            page_type=page_type,
            slug=f"sample-{page_type}",
            title=f"Sample {page_type}",
            body=f"Shared course-material term in the {page_type} page.",
            sources=[] if page_type == "note" else evidence,
        )
        expected[page_type] = path.relative_to(settings.wiki_dir).as_posix()

    reindexed = await client.post("/api/wiki/reindex", headers=headers)
    assert reindexed.status_code == 200, reindexed.text

    listing = await client.get("/api/wiki/pages", params={"course": "ada"})
    assert listing.status_code == 200
    pages = {item["type"]: item for item in listing.json()["items"]}
    assert set(pages) == {"concept", "source", "synthesis", "report", "note"}
    for page_type, page in pages.items():
        assert page["path"] == expected[page_type]

    results = await client.get(
        "/api/wiki/pages",
        params={"q": "shared course-material"},
    )
    assert results.status_code == 200
    assert {item["type"] for item in results.json()["items"]} == {
        "concept",
        "source",
        "synthesis",
        "report",
        "note",
    }


async def test_reindex_accepts_native_yaml_timestamps(
    client: httpx.AsyncClient, login, settings
) -> None:
    headers = await authenticate(client, login)
    path = settings.wiki_dir / "ada" / "notes" / "native-timestamps.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "---\n"
        "schema: atlas/wiki/v1\n"
        "id: ada.note.native-timestamps\n"
        "course: ada\n"
        "type: note\n"
        "title: Native timestamps\n"
        "origin: student\n"
        "ai_generated: false\n"
        "status: draft\n"
        "reviewed_by: null\n"
        "reviewed_at: null\n"
        "sources: []\n"
        "concepts: []\n"
        "tags: []\n"
        "created_at: 2026-01-02T03:04:05Z\n"
        "updated_at: 2026-01-02T03:04:05Z\n"
        "---\n\nBody.\n",
        encoding="utf-8",
    )

    reindexed = await client.post("/api/wiki/reindex", headers=headers)
    assert reindexed.status_code == 200, reindexed.text

    page = (await client.get("/api/wiki/pages/ada.note.native-timestamps")).json()["page"]
    assert page["frontmatter"]["created_at"] == "2026-01-02T03:04:05Z"
    assert page["created_at"] == "2026-01-02T03:04:05Z"


async def test_frontmatter_ownership_cannot_be_spoofed_through_the_api(
    client: httpx.AsyncClient, login
) -> None:
    headers = await authenticate(client, login)

    spoofed = await client.post(
        "/api/wiki/notes",
        json={
            "course": "ada",
            "title": "Spoofed note",
            "body": "Body.",
            "origin": "official",
            "ai_generated": False,
            "status": "approved",
        },
        headers=headers,
    )
    assert spoofed.status_code == 422

    created = (await create_note(client, headers)).json()["page"]
    update = await client.put(
        f"/api/wiki/pages/{created['id']}",
        json={"body": "Changed.", "status": "approved", "origin": "official"},
        headers=headers,
    )
    assert update.status_code == 422
    page = (await client.get(f"/api/wiki/pages/{created['id']}")).json()["page"]
    assert page["origin"] == "student"
    assert page["status"] == "draft"


async def test_withdrawn_pages_are_hidden_from_browse_search_lint_and_locked(
    client: httpx.AsyncClient, login, settings
) -> None:
    headers = await authenticate(client, login)
    created = (
        await create_note(
            client,
            headers,
            title="Withdrawn note",
            body="Recursion withdrawn content.",
            course="ada",
        )
    ).json()["page"]
    page_id = created["id"]
    path = settings.wiki_dir / created["path"]
    frontmatter, body = read_frontmatter(path)
    frontmatter["status"] = "withdrawn"
    path.write_text(
        "---\n"
        + yaml.safe_dump(frontmatter, sort_keys=False, allow_unicode=True)
        + "---\n\n"
        + body
        + "\n",
        encoding="utf-8",
    )
    assert (await client.post("/api/wiki/reindex", headers=headers)).status_code == 200

    searched = await client.get("/api/wiki/pages", params={"q": "recursion", "course": "ada"})
    assert searched.status_code == 200
    assert all(item["id"] != page_id for item in searched.json()["items"])
    listed = await client.get("/api/wiki/pages", params={"course": "ada"})
    assert all(item["id"] != page_id for item in listed.json()["items"])

    hidden = await client.get(f"/api/wiki/pages/{page_id}")
    assert hidden.status_code == 404
    assert hidden.json()["error"]["code"] == "wiki.page_not_found"
    assert (await client.get(f"/api/wiki/pages/{page_id}/evidence")).status_code == 404
    history = await client.get(f"/api/wiki/pages/{page_id}/history")
    assert history.status_code == 200
    assert history.json()["items"]

    update = await client.put(
        f"/api/wiki/pages/{page_id}",
        json={"body": "Changed."},
        headers=headers,
    )
    assert update.status_code == 409
    assert update.json()["error"]["code"] == "wiki.page_locked"
    approve = await client.post(f"/api/wiki/pages/{page_id}/approve", headers=headers)
    assert approve.status_code == 409
    assert approve.json()["error"]["code"] == "wiki.page_locked"
    deprecate = await client.post(f"/api/wiki/pages/{page_id}/deprecate", headers=headers)
    assert deprecate.status_code == 409
    assert deprecate.json()["error"]["code"] == "wiki.page_locked"

    lint = await client.get("/api/wiki/lint")
    assert lint.status_code == 200
    assert all(finding["page_id"] != page_id for finding in lint.json()["findings"])


async def test_lint_accepts_links_to_withdrawn_pages_without_reporting_them(
    client: httpx.AsyncClient, login, settings
) -> None:
    headers = await authenticate(client, login)
    target = (
        await create_note(
            client,
            headers,
            title="Withdrawn link target",
            body="Withdrawn target body.",
            course="ada",
        )
    ).json()["page"]
    path = settings.wiki_dir / target["path"]
    frontmatter, body = read_frontmatter(path)
    frontmatter["status"] = "withdrawn"
    path.write_text(
        "---\n"
        + yaml.safe_dump(frontmatter, sort_keys=False, allow_unicode=True)
        + "---\n\n"
        + body
        + "\n",
        encoding="utf-8",
    )

    linker = (
        await create_note(
            client,
            headers,
            title="Linker note",
            body=f"See [[{target['id']}]] for background.",
            course="ada",
        )
    ).json()["page"]
    lint = await client.get("/api/wiki/lint")
    assert lint.status_code == 200
    findings = lint.json()["findings"]
    assert not any(
        finding["page_id"] == linker["id"]
        and finding["code"] == "wiki.lint.broken_link"
        and finding["details"].get("target") == target["id"]
        for finding in findings
    )
    assert all(finding["page_id"] != target["id"] for finding in findings)


def _write_page(
    wiki_dir: Path,
    *,
    course: str,
    page_type: str,
    slug: str,
    title: str,
    body: str,
    sources: list[dict] | None = None,
    updated_at: datetime | None = None,
    ai_generated: bool | None = None,
) -> Path:
    collections = {
        "concept": "concepts",
        "source": "sources",
        "synthesis": "syntheses",
        "report": "reports",
        "note": "notes",
    }
    id_prefix = {"concept": "concept", "source": "source"}.get(page_type, page_type)
    path = wiki_dir / course / collections[page_type] / f"{slug}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    moment = (updated_at or datetime.now(UTC)).isoformat().replace("+00:00", "Z")
    frontmatter = {
        "schema": "atlas/wiki/v1",
        "id": f"{course}.{id_prefix}.{slug}",
        "course": course,
        "type": page_type,
        "title": title,
        "origin": "official" if page_type == "source" else "ai",
        "ai_generated": page_type != "note" if ai_generated is None else ai_generated,
        "status": "draft",
        "reviewed_by": None,
        "reviewed_at": None,
        "sources": sources or [],
        "concepts": [],
        "tags": [],
        "created_at": moment,
        "updated_at": moment,
    }
    path.write_text(
        "---\n"
        + yaml.safe_dump(frontmatter, sort_keys=False, allow_unicode=True)
        + "---\n\n"
        + body
        + "\n",
        encoding="utf-8",
    )
    return path
