from atlas.quality import assess_page, detect_language


def test_short_text_fails_the_quality_gate() -> None:
    score, status, language = assess_page("Trop court.", min_chars=20, threshold=0.5)

    assert score <= 0.2
    assert status == "failed"
    assert language is None


def test_low_docling_scan_confidence_fails_even_with_good_text() -> None:
    text = "Une liste chainee stocke des noeuds relies pour le cours."

    score, status, _language = assess_page(
        text,
        min_chars=20,
        threshold=0.5,
        scan_confidence=0.2,
    )

    assert score <= 0.2
    assert status == "failed"


def test_good_text_with_high_scan_confidence_passes() -> None:
    text = "Une liste chainee stocke des noeuds relies pour le cours."

    score, status, language = assess_page(
        text,
        min_chars=20,
        threshold=0.5,
        scan_confidence=0.9,
    )

    assert score >= 0.5
    assert status == "pass"
    assert language == "fr"


def test_language_detection_prefers_french_markers() -> None:
    assert detect_language("La liste est une structure de donnees.") == "fr"
    assert detect_language("The list is a data structure.") == "en"
