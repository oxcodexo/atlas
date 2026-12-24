from __future__ import annotations

from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import select

from atlas.models import ChunkEmbedding
from atlas.search import RankingSignals, ranking_boost, reciprocal_rank_fusion
from tests.test_embeddings import ingest, keyword_embedding
from tests.test_search import ingest as ingest_text_source
from tests.test_sources import authenticate

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)


def test_reciprocal_rank_fusion_sums_each_retriever_contribution() -> None:
    fused = reciprocal_rank_fusion(
        [
            ["a", "b"],
            ["b", "c"],
        ],
        k=60,
    )

    assert fused["a"] == pytest.approx(1 / 61)
    assert fused["b"] == pytest.approx(1 / 62 + 1 / 61)
    assert fused["c"] == pytest.approx(1 / 62)
    assert list(sorted(fused, key=fused.get, reverse=True)) == ["b", "a", "c"]


def test_reciprocal_rank_fusion_ignores_duplicates_within_one_ranker() -> None:
    fused = reciprocal_rank_fusion([["a", "a", "b"]], k=60)

    assert fused["a"] == pytest.approx(1 / 61)
    assert fused["b"] == pytest.approx(1 / 63)


def test_ranking_boost_rewards_trust_and_recency() -> None:
    approved = ranking_boost(
        RankingSignals(
            status="approved",
            origin="official",
            exam_relevant=True,
            updated_at=NOW,
        ),
        now=NOW,
    )
    draft = ranking_boost(
        RankingSignals(
            status="draft",
            origin="student",
            exam_relevant=False,
            updated_at=None,
        ),
        now=NOW,
    )

    assert approved == pytest.approx(0.05)
    assert draft == pytest.approx(0.002)
    assert approved > draft


def test_ranking_boost_halves_recency_every_180_days() -> None:
    recent = ranking_boost(
        RankingSignals(
            status="approved",
            origin="ai",
            exam_relevant=False,
            updated_at=NOW,
        ),
        now=NOW,
    )
    stale = ranking_boost(
        RankingSignals(
            status="approved",
            origin="ai",
            exam_relevant=False,
            updated_at=datetime(2025, 12, 12, 12, 0, tzinfo=UTC),
        ),
        now=NOW,
    )

    # 180 days is two half-lives: the recency share falls from 0.006 to 0.0015.
    assert recent == pytest.approx(0.026)
    assert stale == pytest.approx(0.0215)


async def create_note(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    *,
    title: str,
    body: str,
) -> str:
    response = await client.post(
        "/api/wiki/notes",
        json={
            "course": "ada",
            "title": title,
            "body": body,
            "tags": [],
            "concepts": [],
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()["page"]["id"]


async def approve_note(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    page_id: str,
) -> None:
    response = await client.post(f"/api/wiki/pages/{page_id}/approve", headers=headers)
    assert response.status_code == 200, response.text


async def test_hybrid_search_returns_merged_source_and_wiki_results(
    client: httpx.AsyncClient, login, settings, database, fake_upstream
) -> None:
    fake_upstream.embedding_fn = keyword_embedding
    headers = await authenticate(client, login)
    created = await ingest(
        client,
        headers,
        settings,
        database,
        fake_upstream,
        title="Récursivité",
        text="La récursivité est une technique fondamentale.",
    )
    note_id = await create_note(
        client,
        headers,
        title="Récursivité approuvée",
        body="La récursivité résout un problème en s'appelant elle-même.",
    )
    await approve_note(client, headers, note_id)

    response = await client.get("/api/search", params={"q": "récursivité"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["query"] == "récursivité"
    assert body["degraded"] is False
    assert body["degraded_reason"] is None

    by_type = {item["result_type"]: item for item in body["items"]}
    assert set(by_type) == {"source", "wiki"}

    source = by_type["source"]
    assert source["source_id"] == created["id"]
    assert source["status"] == "ready"
    assert source["citation_anchor"].startswith(f"/sources/{created['id']}")
    assert source["citation_url"].endswith(source["citation_anchor"])
    assert set(source["matched_by"]) == {"fulltext", "vector"}
    assert source["score"] == pytest.approx(source["rrf_score"] * (1.0 + source["boost"]))
    assert len(source["evidence"]) == 1
    assert source["evidence"][0]["citation_anchor"] == source["citation_anchor"]
    assert source["evidence"][0]["quote"] == source["text"]
    assert source["evidence"][0]["resolved"] is True
    assert source["evidence"][0]["issues"] == []

    wiki = by_type["wiki"]
    assert wiki["id"] == note_id
    assert wiki["status"] == "approved"
    assert wiki["origin"] == "student"
    assert wiki["citation_anchor"] == f"/wiki/{note_id}"
    assert wiki["citation_url"].endswith(f"/wiki/{note_id}")
    assert wiki["evidence"] == []
    assert wiki["score"] > 0


async def test_hybrid_search_filters_course_kind_format_and_marks_snippets(
    client: httpx.AsyncClient, login, settings, database
) -> None:
    headers = await authenticate(client, login)
    ada_pdf = await ingest_text_source(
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
    ada_docx = await ingest_text_source(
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
    euler_pdf = await ingest_text_source(
        client,
        headers,
        settings,
        database,
        title="EULER exam PDF",
        text="La boucle parcourt une liste de valeurs.",
        filename="euler_exam.pdf",
        course="euler",
        kind="exam",
    )
    note = await client.post(
        "/api/wiki/notes",
        json={
            "course": "ada",
            "title": "Boucle notes",
            "body": "La boucle parcourt une liste de valeurs.",
            "tags": [],
            "concepts": [],
        },
        headers=headers,
    )
    assert note.status_code == 201, note.text
    note_id = note.json()["page"]["id"]

    async def search(**params: str) -> list[dict]:
        response = await client.get("/api/search", params={"q": "boucle", **params})
        assert response.status_code == 200, response.text
        return response.json()["items"]

    slides = await search(course="ada", kind="slides", format="pdf")
    slides_sources = [item for item in slides if item["result_type"] == "source"]
    assert [item["source_id"] for item in slides_sources] == [ada_pdf["id"]]
    assert "<mark>boucle</mark>" in slides_sources[0]["snippet"].lower()
    slides_wiki = [item for item in slides if item["result_type"] == "wiki"]
    slides_wiki_ids = {item["id"] for item in slides_wiki}
    assert note_id in slides_wiki_ids
    assert all(item_id.startswith("ada.") for item_id in slides_wiki_ids)
    note_item = next(item for item in slides_wiki if item["id"] == note_id)
    assert "<mark>boucle</mark>" in note_item["snippet"].lower()

    td = await search(course="ada", kind="td", format="docx")
    assert [item["source_id"] for item in td if item["result_type"] == "source"] == [ada_docx["id"]]
    assert note_id in {item["id"] for item in td if item["result_type"] == "wiki"}

    euler = await search(course="euler")
    assert [item["source_id"] for item in euler if item["result_type"] == "source"] == [
        euler_pdf["id"]
    ]
    euler_wiki_ids = {item["id"] for item in euler if item["result_type"] == "wiki"}
    assert note_id not in euler_wiki_ids
    assert euler_wiki_ids
    assert all(item_id.startswith("euler.") for item_id in euler_wiki_ids)

    docx_only = await search(format="docx")
    assert [item["source_id"] for item in docx_only if item["result_type"] == "source"] == [
        ada_docx["id"]
    ]


async def test_hybrid_search_keeps_drafts_visible_but_below_approved_pages(
    client: httpx.AsyncClient, login, settings, database, fake_upstream
) -> None:
    fake_upstream.embedding_fn = keyword_embedding
    headers = await authenticate(client, login)
    approved_id = await create_note(
        client,
        headers,
        title="Récursivité approuvée",
        body="La récursivité est approuvée par le cours.",
    )
    await approve_note(client, headers, approved_id)
    draft_id = await create_note(
        client,
        headers,
        title="Récursivité brouillon",
        body="La récursivité reste un brouillon.",
    )

    response = await client.get("/api/search", params={"q": "récursivité"})
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    wiki_ids = [item["id"] for item in items if item["result_type"] == "wiki"]
    assert wiki_ids == [approved_id, draft_id]

    approved = next(item for item in items if item.get("id") == approved_id)
    draft = next(item for item in items if item.get("id") == draft_id)
    assert approved["score"] > draft["score"]
    assert approved["status"] == "approved"
    assert draft["status"] == "draft"
    assert "vector" in approved["matched_by"]
    assert draft["matched_by"] == ["fulltext"]


async def test_hybrid_search_boost_orders_equal_fulltext_matches(
    client: httpx.AsyncClient, login, settings, database, fake_upstream
) -> None:
    fake_upstream.embedding_fn = keyword_embedding
    headers = await authenticate(client, login)
    approved_id = await create_note(
        client,
        headers,
        title="Récursivité identique",
        body="La récursivité est identique dans les deux pages.",
    )
    await approve_note(client, headers, approved_id)
    draft_id = await create_note(
        client,
        headers,
        title="Récursivité identique",
        body="La récursivité est identique dans les deux pages.",
    )

    # Disable the vector query so both pages have exactly the same lexical
    # rank. Only the trust boost can decide the order.
    fake_upstream.embedding_status = 502
    response = await client.get("/api/search", params={"q": "récursivité"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["degraded"] is True
    items = body["items"]
    approved = next(item for item in items if item.get("id") == approved_id)
    draft = next(item for item in items if item.get("id") == draft_id)
    assert approved["matched_by"] == ["fulltext"]
    assert draft["matched_by"] == ["fulltext"]
    assert approved["score"] > draft["score"]
    assert approved["boost"] > draft["boost"]


async def test_hybrid_search_reports_degraded_when_the_index_is_empty(
    client: httpx.AsyncClient, login, settings, database, fake_upstream
) -> None:
    await authenticate(client, login)

    response = await client.get("/api/search", params={"q": "récursivité"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["degraded"] is True
    assert body["degraded_reason"] == "embedding.index_empty"
    assert body["degraded_error"]["code"] == "embedding.index_empty"
    assert body["items"] == []


async def test_hybrid_search_degrades_when_the_vector_lookup_fails(
    client: httpx.AsyncClient, login, settings, database, fake_upstream
) -> None:
    fake_upstream.embedding_fn = keyword_embedding
    headers = await authenticate(client, login)
    await ingest(
        client,
        headers,
        settings,
        database,
        fake_upstream,
        title="Récursivité",
        text="La récursivité est une technique fondamentale.",
    )

    # A vector with the wrong dimension makes the pgvector query fail at the
    # database, after the query embedding succeeded.
    async with database.session() as session:
        rows = list(await session.scalars(select(ChunkEmbedding)))
        assert rows
        for row in rows:
            row.embedding = [1.0, 0.0]
            row.dimension = 2
        await session.commit()

    response = await client.get("/api/search", params={"q": "récursivité"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["degraded"] is True
    assert body["degraded_reason"] == "embedding.index_unavailable"
    assert body["degraded_error"]["code"] == "embedding.index_unavailable"
    assert body["items"]
    assert all(item["matched_by"] == ["fulltext"] for item in body["items"])


async def test_hybrid_search_recalls_a_paraphrase_through_the_vector_index(
    client: httpx.AsyncClient, login, settings, database, fake_upstream
) -> None:
    def paraphrase_embedding(text: str) -> list[float]:
        folded = text.casefold()
        if "récurs" in folded or "auto" in folded or "référence" in folded:
            return [1.0, 0.0, 0.0]
        return [0.0, 0.0, 1.0]

    fake_upstream.embedding_fn = paraphrase_embedding
    headers = await authenticate(client, login)
    await ingest(
        client,
        headers,
        settings,
        database,
        fake_upstream,
        title="Récursivité",
        text="La récursivité est une technique fondamentale.",
    )

    response = await client.get("/api/search", params={"q": "auto-référence"})
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert items
    source = next(item for item in items if item["result_type"] == "source")
    assert source["matched_by"] == ["vector"]
    assert source["snippet"]


async def test_hybrid_search_degrades_to_full_text_when_the_query_embedding_fails(
    client: httpx.AsyncClient, login, settings, database, fake_upstream
) -> None:
    fake_upstream.embedding_fn = keyword_embedding
    headers = await authenticate(client, login)
    await ingest(
        client,
        headers,
        settings,
        database,
        fake_upstream,
        title="Récursivité",
        text="La récursivité est une technique fondamentale.",
    )

    fake_upstream.embedding_status = 502
    response = await client.get("/api/search", params={"q": "récursivité"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["degraded"] is True
    assert body["degraded_reason"] == "embedding.request_failed"
    assert body["degraded_error"] == {
        "code": "embedding.request_failed",
        "message": "The embeddings call failed (HTTP 502).",
        "details": {"http_status": 502},
    }
    assert body["items"]
    assert all(item["matched_by"] == ["fulltext"] for item in body["items"])


async def test_hybrid_search_includes_sensitive_sources_for_the_local_owner(
    client: httpx.AsyncClient, login, settings, database, fake_upstream
) -> None:
    fake_upstream.embedding_fn = keyword_embedding
    headers = await authenticate(client, login)
    course = await ingest(
        client,
        headers,
        settings,
        database,
        fake_upstream,
        title="Cours",
        text="La récursivité est une technique fondamentale.",
    )
    personal = await ingest(
        client,
        headers,
        settings,
        database,
        fake_upstream,
        title="Personnel",
        text="La récursivité personnelle.",
        filename="ada_sample.pdf",
        sensitivity="personal",
    )
    restricted = await ingest(
        client,
        headers,
        settings,
        database,
        fake_upstream,
        title="Restreint",
        text="La récursivité restreinte.",
        filename="ada_td.docx",
        sensitivity="restricted",
    )

    response = await client.get("/api/search", params={"q": "récursivité"})
    assert response.status_code == 200, response.text
    source_items = {
        item["source_id"]: item
        for item in response.json()["items"]
        if item["result_type"] == "source"
    }
    assert set(source_items) == {course["id"], personal["id"], restricted["id"]}
    assert source_items[course["id"]]["source"]["sensitivity"] == "course"
    assert source_items[personal["id"]]["source"]["sensitivity"] == "personal"
    assert source_items[restricted["id"]]["source"]["sensitivity"] == "restricted"
