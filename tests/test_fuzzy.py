import pytest

from apmatch.data_gen import CATALOG
from apmatch.fuzzy import description_similarity, match_lines, normalize


def test_normalize_expands_abbreviations_and_units():
    assert normalize("BOLT HEX M8X40 ZN") == ["bolt", "hex", "m8", "40", "zinc"]
    assert "stainless" in normalize("WSHR FLAT M8 SS")


def test_normalize_handles_empty_and_none():
    assert normalize("") == []
    assert normalize(None) == []


def test_identical_descriptions_score_one():
    assert description_similarity("Packing tape 48mm brown", "packing tape 48 mm BROWN") == 1.0


def test_unrelated_descriptions_score_low():
    assert description_similarity("Hydraulic oil ISO 46 20 litre", "Expedited freight surcharge") < 0.2


def test_empty_description_scores_zero():
    assert description_similarity("", "Hex bolt") == 0.0


@pytest.mark.parametrize("item", CATALOG, ids=[c[0] for c in CATALOG])
def test_every_catalog_supplier_wording_beats_same_vendor_alternatives(item):
    own = description_similarity(item[3], item[2])
    others = [description_similarity(item[3], o[2]) for o in CATALOG if o[1] == item[1] and o is not item]
    assert own >= 0.55
    assert own > max(others) + 0.2


def test_match_lines_assigns_one_to_one_despite_shuffled_order(cfg):
    po = [{"description": "Hex bolt M8 x 40mm zinc plated", "qty": 100, "unit_price": 0.18},
          {"description": "Flat washer M8 stainless steel", "qty": 200, "unit_price": 0.05}]
    inv = [{"description": "WSHR FLAT M8 SS", "qty": 200, "unit_price": 0.05},
           {"description": "BOLT HEX M8X40 ZN", "qty": 100, "unit_price": 0.18}]
    out = match_lines(inv, po, cfg)
    assert [o["po_index"] for o in out] == [1, 0]


def test_match_lines_leaves_unrelated_line_unmatched(cfg):
    po = [{"description": "Hex bolt M8 x 40mm zinc plated", "qty": 100, "unit_price": 0.18}]
    inv = [{"description": "BOLT HEX M8X40 ZN", "qty": 100, "unit_price": 0.18},
           {"description": "Fuel surcharge Q4", "qty": 1, "unit_price": 80}]
    out = match_lines(inv, po, cfg)
    assert out[0]["po_index"] == 0 and out[1]["po_index"] is None


def test_match_lines_with_no_po_lines(cfg):
    out = match_lines([{"description": "x", "qty": 1, "unit_price": 1}], [], cfg)
    assert out[0]["po_index"] is None


def test_match_lines_empty_invoice(cfg):
    assert match_lines([], [{"description": "x", "qty": 1, "unit_price": 1}], cfg) == []
