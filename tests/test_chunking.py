from __future__ import annotations

from atlas.chunking import DEFAULT_OVERLAP_TOKENS, DEFAULT_TARGET_TOKENS, chunk_page
from atlas.conversion import ConvertedBlock, ConvertedPage


def make_page(
    text: str,
    *,
    markdown: str | None = None,
    bbox: list[float] | None = None,
    quality_status: str = "pass",
) -> ConvertedPage:
    blocks = []
    if bbox is not None and text.strip():
        blocks.append(
            ConvertedBlock(
                kind="text",
                text=text,
                markdown=markdown if markdown is not None else text,
                bbox=bbox,
            )
        )
    return ConvertedPage(
        page_number=1,
        markdown=text if markdown is None else markdown,
        text=text,
        width=595.0,
        height=842.0,
        blocks=blocks,
        quality_status=quality_status,
    )


def test_short_page_produces_one_non_empty_chunk() -> None:
    page = make_page("Une liste chainee stocke des noeuds.", bbox=[0.1, 0.2, 0.7, 0.3])

    chunks = chunk_page(page)

    assert len(chunks) == 1
    assert chunks[0].text == "Une liste chainee stocke des noeuds."
    assert chunks[0].token_count == 6
    assert chunks[0].bbox == [0.1, 0.2, 0.7, 0.3]
    assert len(chunks[0].content_hash) == 64


def test_empty_page_produces_no_chunk() -> None:
    page = make_page("   \n\t ", markdown="", bbox=[0.0, 0.0, 1.0, 1.0])

    assert chunk_page(page) == []


def test_very_short_page_still_produces_a_chunk() -> None:
    page = make_page("Oui", bbox=[0.2, 0.2, 0.4, 0.3], quality_status="failed")

    chunks = chunk_page(page)

    assert len(chunks) == 1
    assert chunks[0].text == "Oui"


def test_long_page_splits_with_overlap_and_retains_the_bbox() -> None:
    words = [f"mot{i}" for i in range(1000)]
    page = make_page(" ".join(words), bbox=[0.1, 0.1, 0.9, 0.9])

    chunks = chunk_page(page)

    assert [chunk.token_count for chunk in chunks] == [800, 300]
    first = chunks[0].text.split()
    second = chunks[1].text.split()
    assert first[-DEFAULT_OVERLAP_TOKENS:] == second[:DEFAULT_OVERLAP_TOKENS]
    assert len(first) == DEFAULT_TARGET_TOKENS
    assert all(chunk.bbox == [0.1, 0.1, 0.9, 0.9] for chunk in chunks)


def test_chunk_text_is_built_from_text_blocks_when_present() -> None:
    page = ConvertedPage(
        page_number=1,
        markdown="# Titre\n\nPremier paragraphe. Second paragraphe.",
        text="Premier paragraphe.\nSecond paragraphe.",
        width=595.0,
        height=842.0,
        blocks=[
            ConvertedBlock(
                kind="text",
                text="Premier paragraphe.",
                markdown="Premier paragraphe.",
                bbox=[0.1, 0.1, 0.9, 0.2],
            ),
            ConvertedBlock(
                kind="text",
                text="Second paragraphe.",
                markdown="Second paragraphe.",
                bbox=[0.1, 0.3, 0.9, 0.4],
            ),
        ],
        quality_status="pass",
    )

    chunks = chunk_page(page)

    assert len(chunks) == 1
    assert chunks[0].text == "Premier paragraphe. Second paragraphe."
    assert chunks[0].bbox == [0.1, 0.1, 0.9, 0.4]


def test_page_without_positioned_blocks_falls_back_to_whole_page_bbox() -> None:
    page = make_page("Recursion is a fundamental technique.", bbox=None)

    chunks = chunk_page(page)

    assert len(chunks) == 1
    assert chunks[0].bbox == [0.0, 0.0, 1.0, 1.0]


def test_repeated_windows_do_not_create_duplicate_chunks() -> None:
    repeated = " ".join(f"mot{i}" for i in range(700))
    page = make_page(
        f"{repeated} {repeated} {repeated}",
        bbox=[0.0, 0.0, 1.0, 1.0],
    )

    chunks = chunk_page(page)

    hashes = [chunk.content_hash for chunk in chunks]
    assert len(hashes) == len(set(hashes))
    # The first two sliding windows are byte-identical; the second is dropped.
    assert len(chunks) == 2
