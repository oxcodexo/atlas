from __future__ import annotations

from urllib.parse import parse_qs, urlparse

import httpx
from sqlalchemy import select

from atlas.conversion import ConvertedBlock, ConvertedDocument, ConvertedPage
from atlas.db import Database
from atlas.models import Chunk
from atlas.worker import Worker
from tests.fakes import FakeConverter
from tests.test_sources import authenticate, fixture_bytes, upload_source

FRENCH_TEXT = (
    "La récursivité est une technique fondamentale en programmation. "
    "Une fonction récursive s'appelle elle-même pour résoudre un problème. "
    "La récursivité peut remplacer une boucle et simplifier les structures de données."
)
ENGLISH_TEXT = (
    "Recursion is a fundamental technique in programming. "
    "A recursive function calls itself to solve a problem. "
    "Recursion can replace a loop and simplify data structures."
)


def page(
    text: str,
    *,
    page_number: int = 1,
    bbox: list[float] | None = None,
) -> ConvertedPage:
    blocks = []
    if text.strip():
        blocks.append(
            ConvertedBlock(
                kind="text",
                text=text,
                markdown=text,
                bbox=bbox if bbox is not None else [0.1, 0.2, 0.8, 0.4],
            )
        )
    return ConvertedPage(
        page_number=page_number,
        markdown=text,
        text=text,
        width=595.0,
        height=842.0,
        blocks=blocks,
    )


async def ingest(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    settings,
    database: Database,
    *,
    title: str,
    text: str | None = None,
    pages: list[ConvertedPage] | None = None,
    filename: str = "ada_sample.pdf",
    course: str = "ada",
    kind: str = "slides",
    sensitivity: str = "course",
) -> dict:
    created = (
        await upload_source(
            client,
            headers,
            filename=filename,
            data=fixture_bytes("ada_sample.pdf") + f"\n% {title}\n".encode(),
            title=title,
            course=course,
            kind=kind,
            sensitivity=sensitivity,
        )
    ).json()
    document = ConvertedDocument(pages=pages if pages is not None else [page(text or "")])
    worker = Worker(
        settings,
        database,
        worker_id="search-test",
        converter=FakeConverter(document),
    )
    assert await worker.run_once() is True
    return created


async def chunk_rows(database: Database) -> list[Chunk]:
    async with database.session() as session:
        return list(await session.scalars(select(Chunk).order_by(Chunk.page_number)))


async def test_search_finds_french_and_english_chunks_with_snippets(
    client: httpx.AsyncClient, login, settings, database: Database
) -> None:
    headers = await authenticate(client, login)
    french = await ingest(
        client,
        headers,
        settings,
        database,
        title="Récursivité",
        text=FRENCH_TEXT,
        filename="ada_sample.pdf",
    )
    english = await ingest(
        client,
        headers,
        settings,
        database,
        title="Recursion",
        text=ENGLISH_TEXT,
        filename="ada_td.docx",
        kind="td",
    )

    response = await client.get("/api/search/sources", params={"q": "récursivité"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["query"] == "récursivité"
    assert len(body["items"]) == 1
    result = body["items"][0]
    assert result["source_id"] == french["id"]
    assert result["source"]["title"] == "Récursivité"
    assert result["source"]["format"] == "pdf"
    assert result["format"] == "pdf"
    assert result["page"] == 1
    assert result["bbox"] == [0.1, 0.2, 0.8, 0.4]
    assert "récursivité" in result["snippet"].lower()
    assert result["score"] > 0

    response = await client.get("/api/search/sources", params={"q": "recursion"})
    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["source_id"] for item in items] == [english["id"]]
    assert items[0]["source"]["format"] == "docx"
    assert "recursion" in items[0]["snippet"].lower()

    rows = await chunk_rows(database)
    assert len(rows) == 2
    async with database.session() as session:
        vectors = list(await session.execute(select(Chunk.tsv_french, Chunk.tsv_english)))
    assert len(vectors) == 2
    assert all(
        french_tsv is not None and english_tsv is not None for french_tsv, english_tsv in vectors
    )


async def test_search_filters_compose_by_course_kind_and_format(
    client: httpx.AsyncClient, login, settings, database: Database
) -> None:
    headers = await authenticate(client, login)
    slides_pdf = await ingest(
        client,
        headers,
        settings,
        database,
        title="ADA slides PDF",
        text="La boucle parcourt une liste de valeurs.",
        filename="ada_sample.pdf",
        course="ada",
        kind="slides",
    )
    td_docx = await ingest(
        client,
        headers,
        settings,
        database,
        title="ADA TD DOCX",
        text="La boucle parcourt une liste de valeurs.",
        filename="ada_td.docx",
        course="ada",
        kind="td",
    )
    exam_pdf = await ingest(
        client,
        headers,
        settings,
        database,
        title="EULER exam PDF",
        text="La boucle parcourt une liste de valeurs.",
        filename="ada_sample.pdf",
        course="euler",
        kind="exam",
    )
    image = await ingest(
        client,
        headers,
        settings,
        database,
        title="ADA slides image",
        text="La boucle parcourt une liste de valeurs.",
        filename="ada_scan.png",
        course="ada",
        kind="slides",
    )
    slides_pptx = await ingest(
        client,
        headers,
        settings,
        database,
        title="ADA slides PPTX",
        text="La boucle parcourt une liste de valeurs.",
        filename="ada_slides.pptx",
        course="ada",
        kind="slides",
    )

    async def sources(**params: str) -> set[str]:
        response = await client.get("/api/search/sources", params={"q": "boucle", **params})
        assert response.status_code == 200, response.text
        items = response.json()["items"]
        for item in items:
            assert item["format"] == item["source"]["format"]
        return {item["source_id"] for item in items}

    assert await sources() == {
        slides_pdf["id"],
        td_docx["id"],
        exam_pdf["id"],
        image["id"],
        slides_pptx["id"],
    }
    assert await sources(course="euler") == {exam_pdf["id"]}
    assert await sources(kind="td") == {td_docx["id"]}
    assert await sources(format="docx") == {td_docx["id"]}
    assert await sources(format="image") == {image["id"]}
    assert await sources(format="pptx") == {slides_pptx["id"]}
    assert await sources(course="ada", kind="slides") == {
        slides_pdf["id"],
        image["id"],
        slides_pptx["id"],
    }
    assert await sources(course="ada", kind="slides", format="pdf") == {slides_pdf["id"]}
    assert await sources(course="turing") == set()


async def test_search_excludes_trashed_and_superseded_sources_but_keeps_citations(
    client: httpx.AsyncClient, login, settings, database: Database
) -> None:
    headers = await authenticate(client, login)
    created = await ingest(
        client,
        headers,
        settings,
        database,
        title="Trash me",
        text="La récursivité est expliquée ici.",
    )

    found = await client.get("/api/search/sources", params={"q": "récursivité"})
    assert [item["source_id"] for item in found.json()["items"]] == [created["id"]]

    replacement = await client.post(
        f"/api/sources/{created['id']}/versions",
        files={
            "file": (
                "ada_sample.pdf",
                fixture_bytes("ada_sample.pdf") + b"\n% search revision 2\n",
                "application/pdf",
            )
        },
        headers=headers,
    )
    assert replacement.status_code == 201, replacement.text
    replacement_id = replacement.json()["id"]
    worker = Worker(
        settings,
        database,
        worker_id="search-test",
        converter=FakeConverter(
            ConvertedDocument(pages=[page("La récursivité est expliquée ici.")])
        ),
    )
    assert await worker.run_once() is True

    found = await client.get("/api/search/sources", params={"q": "récursivité"})
    assert [item["source_id"] for item in found.json()["items"]] == [replacement_id]

    # Superseding a source keeps its old citation resolvable.
    assert (await client.get(f"/api/sources/{created['id']}")).status_code == 200
    assert (await client.get(f"/api/sources/{created['id']}/pages/1")).status_code == 200

    trashed = await client.post(f"/api/sources/{replacement_id}/trash", headers=headers)
    assert trashed.status_code == 200, trashed.text
    assert trashed.json()["trashed_at"] is not None

    found = await client.get("/api/search/sources", params={"q": "récursivité"})
    assert found.status_code == 200
    assert found.json()["items"] == []

    # Trash hides the source from search but not from old citations.
    for source_id in (created["id"], replacement_id):
        detail = await client.get(f"/api/sources/{source_id}")
        assert detail.status_code == 200
        assert detail.json()["trashed_at"] is not None
        assert (await client.get(f"/api/sources/{source_id}/pages/1")).status_code == 200


async def test_short_and_empty_pages_are_chunked_once_and_reingest_does_not_duplicate(
    client: httpx.AsyncClient, login, settings, database: Database
) -> None:
    headers = await authenticate(client, login)
    created = await ingest(
        client,
        headers,
        settings,
        database,
        title="Short pages",
        pages=[
            page("Récursion", page_number=1),
            page("", page_number=2),
            page("Une liste chainee stocke des noeuds.", page_number=3),
        ],
    )

    rows = await chunk_rows(database)
    assert [(row.page_number, row.text) for row in rows] == [
        (1, "Récursion"),
        (3, "Une liste chainee stocke des noeuds."),
    ]
    assert len({row.content_hash for row in rows}) == len(rows)

    found = await client.get("/api/search/sources", params={"q": "Récursion"})
    assert found.status_code == 200
    assert len(found.json()["items"]) == 1
    assert found.json()["items"][0]["page"] == 1

    reingest = await client.post(f"/api/sources/{created['id']}/reingest", headers=headers)
    assert reingest.status_code == 202
    worker = Worker(
        settings,
        database,
        worker_id="search-test",
        converter=FakeConverter(
            ConvertedDocument(
                pages=[
                    page("Récursion", page_number=1),
                    page("", page_number=2),
                    page("Une liste chainee stocke des noeuds.", page_number=3),
                ]
            )
        ),
    )
    assert await worker.run_once() is True

    rows = await chunk_rows(database)
    assert len(rows) == 2
    assert len({row.content_hash for row in rows}) == len(rows)


async def test_search_result_citation_anchor_resolves_to_the_page_and_bbox(
    client: httpx.AsyncClient, login, settings, database: Database
) -> None:
    headers = await authenticate(client, login)
    created = await ingest(
        client,
        headers,
        settings,
        database,
        title="Citation",
        text=FRENCH_TEXT,
        filename="ada_sample.pdf",
    )

    response = await client.get("/api/search/sources", params={"q": "récursivité"})
    result = response.json()["items"][0]

    parsed = urlparse(result["citation_anchor"])
    assert parsed.path == f"/sources/{created['id']}"
    query = parse_qs(parsed.query)
    assert query["page"] == [str(result["page"])]
    assert query["bbox"] == [",".join(str(value) for value in result["bbox"])]
    assert result["citation_url"].endswith(result["citation_anchor"])
    assert result["citation_url"].startswith("http://127.0.0.1:8000")

    page_response = await client.get(f"/api/sources/{created['id']}/pages/{result['page']}")
    assert page_response.status_code == 200
    assert result["bbox"] == page_response.json()["blocks"][0]["bbox"]

    second = await client.get("/api/search/sources", params={"q": "récursivité"})
    assert second.json()["items"][0]["citation_anchor"] == result["citation_anchor"]


async def test_source_search_keeps_sensitive_sources_visible_to_the_local_owner(
    client: httpx.AsyncClient, login, settings, database: Database
) -> None:
    headers = await authenticate(client, login)
    course = await ingest(
        client,
        headers,
        settings,
        database,
        title="Cours récursif",
        text=FRENCH_TEXT,
        filename="ada_sample.pdf",
    )
    personal = await ingest(
        client,
        headers,
        settings,
        database,
        title="Notes personnelles",
        text=FRENCH_TEXT,
        filename="ada_td.docx",
        sensitivity="personal",
    )
    restricted = await ingest(
        client,
        headers,
        settings,
        database,
        title="Corrigé restreint",
        text=FRENCH_TEXT,
        filename="ada_slides.pptx",
        sensitivity="restricted",
    )

    response = await client.get("/api/search/sources", params={"q": "récursivité"})
    assert response.status_code == 200, response.text
    items = {item["source_id"]: item for item in response.json()["items"]}
    assert set(items) == {course["id"], personal["id"], restricted["id"]}
    assert items[course["id"]]["source"]["sensitivity"] == "course"
    assert items[personal["id"]]["source"]["sensitivity"] == "personal"
    assert items[restricted["id"]]["source"]["sensitivity"] == "restricted"


async def test_search_rejects_an_empty_query_and_returns_no_results_for_unknown_terms(
    client: httpx.AsyncClient, login
) -> None:
    await authenticate(client, login)

    empty = await client.get("/api/search/sources", params={"q": "   "})
    assert empty.status_code == 400
    assert empty.json()["error"]["code"] == "search.empty_query"

    missing = await client.get("/api/search/sources")
    assert missing.status_code == 400
    assert missing.json()["error"]["code"] == "search.empty_query"

    unknown = await client.get("/api/search/sources", params={"q": "introuvable"})
    assert unknown.status_code == 200
    assert unknown.json()["items"] == []
