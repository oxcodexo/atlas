from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from atlas.config import Settings
from atlas.conversion import DoclingConverter


class FormulaItem:
    def __init__(self, text: str, page_number: int = 2) -> None:
        self.text = text
        self.prov = [
            SimpleNamespace(
                page_no=page_number,
                bbox=SimpleNamespace(
                    l=10,
                    r=110,
                    t=20,
                    b=40,
                    coord_origin=SimpleNamespace(value="TOPLEFT"),
                ),
            )
        ]


class FakePageItem:
    size = SimpleNamespace(width=200, height=400)


def test_formula_items_become_formula_blocks_with_normalized_bboxes(
    settings: Settings,
) -> None:
    converter = DoclingConverter(settings)

    block: Any = converter._item_block(
        FormulaItem("f(n) = n x f(n - 1)"),
        document=object(),
        page_number=2,
        page_items={2: FakePageItem()},
    )

    assert block.kind == "formula"
    assert block.text == "f(n) = n x f(n - 1)"
    assert block.markdown == "$$\nf(n) = n x f(n - 1)\n$$"
    assert block.bbox == [0.05, 0.05, 0.55, 0.1]
