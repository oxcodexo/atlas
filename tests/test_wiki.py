from __future__ import annotations

import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import yaml
from sqlalchemy import select

from atlas.db import Database
from atlas.models import (
    ConceptEdge,
    ReviewItem,
    WikiEvidence,
    WikiLink,
    WikiPageEmbedding,
)
from atlas.models import (
    WikiPage as WikiPageRow,
)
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
    routed = (
        await create_note(client, headers, title="Routed target", body="Routed body.")
    ).json()["page"]
    source = (
        await create_note(
            client,
            headers,
            title="Source note",
            body=(
                f"See [[{linked['id']}]], [relative](linked-target.md), "
                f"[route](/wiki/{routed['id']}), or [external](https://example.com/x.md)."
            ),
        )
    ).json()["page"]

    page = (await client.get(f"/api/wiki/pages/{source['id']}")).json()["page"]
    assert page["links"] == {
        linked["id"]: linked["id"],
        "linked-target.md": linked["id"],
        routed["id"]: routed["id"],
    }
    assert page["deleted_links"] == []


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
    aliases: list[str] | None = None,
    prerequisites: list[str] | None = None,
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
    if aliases:
        frontmatter["aliases"] = aliases
    if prerequisites:
        frontmatter["prerequisites"] = prerequisites
    path.write_text(
        "---\n"
        + yaml.safe_dump(frontmatter, sort_keys=False, allow_unicode=True)
        + "---\n\n"
        + body
        + "\n",
        encoding="utf-8",
    )
    return path


async def test_delete_impact_lists_incoming_links_and_pending_reviews(
    client: httpx.AsyncClient, login, settings
) -> None:
    headers = await authenticate(client, login)
    target_id = "ada.concept.delete-me"
    alias_id = "ada.concept.delete-me-old"
    alias_path = "ada/concepts/delete-me-old.md"
    target_path = "ada/concepts/delete-me.md"
    _write_page(
        settings.wiki_dir,
        course="ada",
        page_type="concept",
        slug="delete-me",
        title="Delete me",
        body="Target body.",
        aliases=[alias_id, alias_path],
        prerequisites=["ada.concept.recursion"],
        sources=[
            {
                "source_id": "ada-s04",
                "page": 1,
                "quote": "Target quote.",
                "bbox": [0.1, 0.2, 0.8, 0.3],
            }
        ],
    )
    reindexed = await client.post("/api/wiki/reindex", headers=headers)
    assert reindexed.status_code == 200, reindexed.text

    alpha = (
        await create_note(
            client,
            headers,
            title="Alpha wiki linker",
            body=f"See [[{target_id}]] and [[{alias_id}]].",
        )
    ).json()["page"]
    beta = (
        await create_note(
            client,
            headers,
            title="Beta relative linker",
            body="See [relative](../concepts/delete-me.md).",
        )
    ).json()["page"]
    unrelated = (await create_note(client, headers, title="Unrelated review target")).json()["page"]

    target_review = await client.post(
        "/api/review/items",
        json={
            "kind": "wiki_page",
            "target_id": target_id,
            "reason": "Check target before deletion.",
        },
        headers=headers,
    )
    assert target_review.status_code == 201, target_review.text
    alias_review = await client.post(
        "/api/review/items",
        json={
            "kind": "wiki_page",
            "target_id": alias_id,
            "reason": "Check alias before deletion.",
        },
        headers=headers,
    )
    assert alias_review.status_code == 201, alias_review.text
    path_review = await client.post(
        "/api/review/items",
        json={
            "kind": "wiki_page",
            "target_id": target_path,
            "reason": "Check path before deletion.",
        },
        headers=headers,
    )
    assert path_review.status_code == 201, path_review.text
    unrelated_review = await client.post(
        "/api/review/items",
        json={
            "kind": "wiki_page",
            "target_id": unrelated["id"],
            "reason": "Keep this review pending.",
        },
        headers=headers,
    )
    assert unrelated_review.status_code == 201, unrelated_review.text

    for page_key in (target_id, alias_id):
        response = await client.get(f"/api/wiki/pages/{page_key}/delete-impact", headers=headers)
        assert response.status_code == 200, response.text
        impact = response.json()
        assert impact["page"]["id"] == target_id
        assert impact["page"]["title"] == "Delete me"
        assert impact["page"]["path"] == "ada/concepts/delete-me.md"
        assert impact["page"]["type"] == "concept"
        assert impact["page"]["status"] == "draft"

        assert impact["incoming_links"] == [
            {
                "id": alpha["id"],
                "title": "Alpha wiki linker",
                "path": alpha["path"],
                "course": "ada",
                "type": "note",
                "status": "draft",
                "targets": [target_id, alias_id],
            },
            {
                "id": beta["id"],
                "title": "Beta relative linker",
                "path": beta["path"],
                "course": "ada",
                "type": "note",
                "status": "draft",
                "targets": ["../concepts/delete-me.md"],
            },
        ]

        pending = impact["pending_reviews"]
        assert {item["target_id"] for item in pending} == {target_id, alias_id, target_path}
        assert len(pending) == 3
        for item in pending:
            assert item["kind"] == "wiki_page"
            assert item["course"] == "ada"
            assert item["tier"] == "normal"
            assert item["status"] == "pending"
            assert item["title"] == "Delete me"
            assert item["requester"] == "student"
            assert item["assignee"] == "student"
            assert item["reason"] in {
                "Check target before deletion.",
                "Check alias before deletion.",
                "Check path before deletion.",
            }
            assert item["created_at"]


async def test_source_pages_reject_delete_impact_and_delete(
    client: httpx.AsyncClient, login, settings
) -> None:
    headers = await authenticate(client, login)
    _write_page(
        settings.wiki_dir,
        course="ada",
        page_type="source",
        slug="protected-source",
        title="Protected source",
        body="Extracted source body.",
    )
    reindexed = await client.post("/api/wiki/reindex", headers=headers)
    assert reindexed.status_code == 200, reindexed.text
    created = await create_note(client, headers, title="Index companion note")
    assert created.status_code == 201, created.text
    page_id = "ada.source.protected-source"
    page_path = settings.wiki_dir / "ada" / "sources" / "protected-source.md"
    assert page_path.is_file()

    impact = await client.get(f"/api/wiki/pages/{page_id}/delete-impact", headers=headers)
    assert impact.status_code == 409
    assert impact.json()["error"]["code"] == "wiki.source_page_not_deletable"

    without_csrf = await client.delete(f"/api/wiki/pages/{page_id}")
    assert without_csrf.status_code == 403
    assert without_csrf.json()["error"]["code"] == "auth.csrf_invalid"

    blocked = await client.delete(f"/api/wiki/pages/{page_id}", headers=headers)
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "wiki.source_page_not_deletable"
    assert page_path.is_file()
    assert "Protected source" in (settings.wiki_dir / "ada" / "index.md").read_text(
        encoding="utf-8"
    )
    assert f"wiki: delete {page_id}" not in git(settings.wiki_dir, "log", "--format=%s")

    missing = await client.delete("/api/wiki/pages/ada.note.missing", headers=headers)
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "wiki.page_not_found"


async def test_deleting_wiki_page_removes_index_rows_commits_git_withdraws_reviews_and_audits(
    client: httpx.AsyncClient,
    login,
    settings,
    database: Database,
) -> None:
    headers = await authenticate(client, login)
    target_id = "ada.concept.delete-target"
    alias_id = "ada.concept.old-delete-target"
    alias_path = "ada/concepts/old-delete-target.md"
    _write_page(
        settings.wiki_dir,
        course="ada",
        page_type="concept",
        slug="delete-target",
        title="Delete target",
        body="Delete target body with **markup**.\n\nSee [[ada.concept.recursion]].",
        aliases=[alias_id, alias_path],
        prerequisites=["ada.concept.recursion"],
        sources=[
            {
                "source_id": "ada-s04",
                "page": 1,
                "quote": "Delete target quote.",
                "bbox": [0.1, 0.2, 0.8, 0.3],
            }
        ],
    )
    reindexed = await client.post("/api/wiki/reindex", headers=headers)
    assert reindexed.status_code == 200, reindexed.text
    target_path = "ada/concepts/delete-target.md"

    linker = (
        await create_note(
            client,
            headers,
            title="Delete linker",
            body=(
                f"Still links to [[{target_id}]] and [relative](../concepts/delete-target.md). "
                "Also see [external](https://example.com/guide.md) and [missing](never-created.md)."
            ),
        )
    ).json()["page"]
    unrelated = (await create_note(client, headers, title="Unrelated pending note")).json()["page"]

    target_review = await client.post(
        "/api/review/items",
        json={
            "kind": "wiki_page",
            "target_id": target_id,
            "reason": "Target review.",
        },
        headers=headers,
    )
    assert target_review.status_code == 201, target_review.text
    target_review_id = target_review.json()["item"]["id"]
    alias_review = await client.post(
        "/api/review/items",
        json={
            "kind": "wiki_page",
            "target_id": alias_id,
            "reason": "Alias review.",
        },
        headers=headers,
    )
    assert alias_review.status_code == 201, alias_review.text
    alias_review_id = alias_review.json()["item"]["id"]
    path_review = await client.post(
        "/api/review/items",
        json={
            "kind": "wiki_page",
            "target_id": target_path,
            "reason": "Path review.",
        },
        headers=headers,
    )
    assert path_review.status_code == 201, path_review.text
    path_review_id = path_review.json()["item"]["id"]
    unrelated_review = await client.post(
        "/api/review/items",
        json={
            "kind": "wiki_page",
            "target_id": unrelated["id"],
            "reason": "Keep unrelated review pending.",
        },
        headers=headers,
    )
    assert unrelated_review.status_code == 201, unrelated_review.text
    unrelated_review_id = unrelated_review.json()["item"]["id"]

    async with database.session() as session:
        session.add(
            WikiPageEmbedding(
                page_id=target_id,
                model="test-embedding",
                content_hash="a" * 64,
                embedding=[0.1, 0.2, 0.3],
                dimension=3,
            )
        )
        await session.commit()
        assert await session.scalar(
            select(WikiLink.id).where(WikiLink.page_id == target_id).limit(1)
        )
        assert await session.scalar(
            select(WikiEvidence.id).where(WikiEvidence.page_id == target_id).limit(1)
        )
        assert await session.scalar(
            select(ConceptEdge.id).where(ConceptEdge.source_page_id == target_id).limit(1)
        )

    previous_head = git(settings.wiki_dir, "rev-parse", "HEAD").strip()

    deleted = await client.delete(f"/api/wiki/pages/{target_id}", headers=headers)
    assert deleted.status_code == 200, deleted.text
    body = deleted.json()
    assert body["page"]["id"] == target_id
    assert body["page"]["title"] == "Delete target"
    assert body["page"]["path"] == target_path
    assert "status" not in body["page"]
    assert len(body["commit"]) == 40
    assert set(body["withdrawn_review_ids"]) == {
        target_review_id,
        alias_review_id,
        path_review_id,
    }

    assert not (settings.wiki_dir / target_path).exists()
    root_index = (settings.wiki_dir / "index.md").read_text(encoding="utf-8")
    course_index = (settings.wiki_dir / "ada" / "index.md").read_text(encoding="utf-8")
    write_log = (settings.wiki_dir / "write-log.md").read_text(encoding="utf-8")
    assert "Delete target" not in root_index
    assert "Delete target" not in course_index
    assert f"wiki: delete {target_id} [deleted] by student" in write_log
    assert body["commit"] == git(settings.wiki_dir, "rev-parse", "HEAD").strip()
    assert git(settings.wiki_dir, "log", "-1", "--format=%s").strip() == (
        f"wiki: delete {target_id} [deleted] by student"
    )
    commit_body = git(settings.wiki_dir, "log", "-1", "--format=%B")
    assert f"Wiki-Page: {target_id}" in commit_body
    assert "Wiki-Action: delete" in commit_body
    assert "Wiki-Actor: student" in commit_body
    assert "Wiki-Status: deleted" in commit_body
    assert git(settings.wiki_dir, "log", "-1", "--format=%an").strip() == "student"
    assert git(settings.wiki_dir, "status", "--porcelain") == ""
    # The deleted Markdown remains recoverable from the previous Git commit.
    assert "Delete target body with **markup**." in git(
        settings.wiki_dir, "show", f"{previous_head}:{target_path}"
    )

    async with database.session() as session:
        assert await session.get(WikiPageRow, target_id) is None
        assert (
            list(await session.scalars(select(WikiLink).where(WikiLink.page_id == target_id))) == []
        )
        assert (
            list(
                await session.scalars(select(WikiEvidence).where(WikiEvidence.page_id == target_id))
            )
            == []
        )
        assert (
            list(
                await session.scalars(
                    select(WikiPageEmbedding).where(WikiPageEmbedding.page_id == target_id)
                )
            )
            == []
        )
        assert (
            list(
                await session.scalars(
                    select(ConceptEdge).where(ConceptEdge.source_page_id == target_id)
                )
            )
            == []
        )

        linker_links = list(
            await session.scalars(select(WikiLink).where(WikiLink.page_id == linker["id"]))
        )
        assert {link.target for link in linker_links} == {
            target_id,
            "../concepts/delete-target.md",
            "never-created.md",
        }
        assert all(not link.resolved and link.target_page_id is None for link in linker_links)

        rows = {str(row.id): row for row in await session.scalars(select(ReviewItem))}
        for review_id in (target_review_id, alias_review_id, path_review_id):
            row = rows[review_id]
            assert row.status == "withdrawn"
            assert row.decision is None
            assert row.decided_by == "student"
            assert row.decided_at is not None
        assert rows[unrelated_review_id].status == "pending"
        assert rows[unrelated_review_id].decision is None
        assert rows[unrelated_review_id].decided_by is None

    pending = await client.get("/api/review/items", params={"status": "pending"}, headers=headers)
    assert pending.status_code == 200, pending.text
    pending_ids = {item["id"] for item in pending.json()["items"]}
    assert pending_ids == {unrelated_review_id}
    withdrawn = await client.get(
        "/api/review/items", params={"status": "withdrawn"}, headers=headers
    )
    assert withdrawn.status_code == 200, withdrawn.text
    assert {item["id"] for item in withdrawn.json()["items"]} == {
        target_review_id,
        alias_review_id,
        path_review_id,
    }
    count = await client.get("/api/review/pending-count", headers=headers)
    assert count.json()["pending_count"] == 1
    decided = await client.post(
        f"/api/review/items/{target_review_id}/decide",
        json={"decision": "approved"},
        headers=headers,
    )
    assert decided.status_code == 409
    assert decided.json()["error"]["code"] == "review.item_closed"

    for page_key in (target_id, alias_id):
        gone = await client.get(f"/api/wiki/pages/{page_key}", headers=headers)
        assert gone.status_code == 404
        assert gone.json()["error"]["code"] == "wiki.page_not_found"
        impact_gone = await client.get(f"/api/wiki/pages/{page_key}/delete-impact", headers=headers)
        assert impact_gone.status_code == 404
    repeated = await client.delete(f"/api/wiki/pages/{target_id}", headers=headers)
    assert repeated.status_code == 404
    assert repeated.json()["error"]["code"] == "wiki.page_not_found"

    linker_page = (await client.get(f"/api/wiki/pages/{linker['id']}", headers=headers)).json()[
        "page"
    ]
    assert linker_page["links"] == {}
    assert linker_page["deleted_links"] == [
        target_id,
        "../concepts/delete-target.md",
    ]
    assert target_id in linker_page["body"]
    assert "../concepts/delete-target.md" in linker_page["body"]

    audits = await client.get(
        "/api/system/audit",
        params={"action": "wiki.page.delete"},
        headers=headers,
    )
    assert audits.status_code == 200, audits.text
    items = audits.json()["items"]
    assert len(items) == 1
    audit = items[0]
    assert audit["actor"] == "student"
    assert audit["target_type"] == "wiki_page"
    assert audit["target_id"] == target_id
    details = audit["details"]
    assert details["page_id"] == target_id
    assert details["course"] == "ada"
    assert details["type"] == "concept"
    assert details["title"] == "Delete target"
    assert details["path"] == target_path
    assert details["previous_status"] == "draft"
    assert details["commit"] == body["commit"]
    assert details["aliases"] == [alias_id, alias_path]
    assert details["incoming_links"] == [
        {
            "id": linker["id"],
            "title": "Delete linker",
            "targets": [target_id, "../concepts/delete-target.md"],
        }
    ]
    assert set(details["withdrawn_review_ids"]) == {
        target_review_id,
        alias_review_id,
        path_review_id,
    }
