import pandas as pd
import pytest

from apmatch.matcher import run_match
from tests.conftest import make_frames, po_line

BOLT_INV = "BOLT HEX M8X40 ZN"


def _one(frames, cfg):
    res = run_match(frames, cfg)
    return res.invoices.iloc[0].to_dict(), res


def _inv(qty=100, price=1.00, **kw):
    return {"invoice_id": kw.pop("invoice_id", "I1"), "lines": [{"description": BOLT_INV, "qty": qty, "unit_price": price}], **kw}


def test_clean_invoice_matches(cfg):
    f = make_frames([po_line()], [("G1", "PO-1", 1, 100)], [_inv()])
    inv, res = _one(f, cfg)
    assert inv["status"] == "MATCHED" and inv["reason_codes"] == "" and inv["amount_at_risk"] == 0
    assert res.lines.iloc[0]["po_line_no"] == 1


def test_price_within_tolerance(cfg):
    f = make_frames([po_line()], [("G1", "PO-1", 1, 100)], [_inv(price=1.01)])
    inv, _ = _one(f, cfg)
    assert inv["status"] == "MATCHED_TOLERANCE"


def test_price_variance_over_pct(cfg):
    f = make_frames([po_line()], [("G1", "PO-1", 1, 100)], [_inv(price=1.10)])
    inv, _ = _one(f, cfg)
    assert inv["status"] == "EXCEPTION" and inv["primary_reason"] == "PRICE_VARIANCE"
    assert inv["amount_at_risk"] == pytest.approx(10.0)


def test_price_variance_by_absolute_cap_even_under_pct(cfg):
    # 1% over on a $10,000 line = $100 > $50 cap
    f = make_frames([po_line(qty=1000, price=10.0)], [("G1", "PO-1", 1, 1000)], [_inv(qty=1000, price=10.10)])
    inv, _ = _one(f, cfg)
    assert "PRICE_VARIANCE" in inv["reason_codes"]


def test_under_price_not_flagged_by_default(cfg):
    f = make_frames([po_line()], [("G1", "PO-1", 1, 100)], [_inv(price=0.80)])
    inv, _ = _one(f, cfg)
    assert inv["status"] == "MATCHED"


def test_short_ship_flags_qty_over_receipt(cfg):
    f = make_frames([po_line()], [("G1", "PO-1", 1, 60)], [_inv()])
    inv, _ = _one(f, cfg)
    assert inv["primary_reason"] == "QTY_OVER_RECEIPT"
    assert inv["amount_at_risk"] == pytest.approx(40.0)


def test_missing_receipt(cfg):
    f = make_frames([po_line()], [], [_inv()])
    inv, _ = _one(f, cfg)
    assert inv["primary_reason"] == "MISSING_RECEIPT" and inv["amount_at_risk"] == pytest.approx(100.0)


def test_qty_over_po(cfg):
    f = make_frames([po_line()], [("G1", "PO-1", 1, 120)], [_inv(qty=120)])
    inv, _ = _one(f, cfg)
    assert "QTY_OVER_PO" in inv["reason_codes"].split(";")


def test_partial_deliveries_two_receipts_two_invoices_match(cfg):
    f = make_frames([po_line()], [("G1", "PO-1", 1, 60), ("G2", "PO-1", 1, 40)],
                    [_inv(qty=60, invoice_id="I1", invoice_number="N1"),
                     _inv(qty=40, invoice_id="I2", invoice_number="N2", invoice_date="2026-10-15")])
    res = run_match(f, cfg)
    assert list(res.invoices["status"]) == ["MATCHED", "MATCHED"]


def test_second_partial_invoice_without_second_receipt_is_flagged(cfg):
    f = make_frames([po_line()], [("G1", "PO-1", 1, 60)],
                    [_inv(qty=60, invoice_id="I1", invoice_number="N1"),
                     _inv(qty=40, invoice_id="I2", invoice_number="N2", invoice_date="2026-10-15")])
    res = run_match(f, cfg).invoices.set_index("invoice_id")
    assert res.loc["I1", "status"] == "MATCHED"
    assert res.loc["I2", "primary_reason"] == "QTY_OVER_RECEIPT"


def test_wrong_vendor_holds_full_amount(cfg):
    f = make_frames([po_line()], [("G1", "PO-1", 1, 100)], [_inv(vendor_id="V2")])
    inv, _ = _one(f, cfg)
    assert inv["primary_reason"] == "VENDOR_MISMATCH"
    assert inv["amount_at_risk"] == pytest.approx(inv["total_amount"])


def test_unknown_po(cfg):
    f = make_frames([po_line()], [("G1", "PO-1", 1, 100)], [_inv(po_number="PO-404")])
    inv, _ = _one(f, cfg)
    assert inv["primary_reason"] == "NO_PO"


def test_tax_mismatch(cfg):
    f = make_frames([po_line()], [("G1", "PO-1", 1, 100)], [_inv(tax_amount=12.00)])
    inv, _ = _one(f, cfg)
    assert inv["primary_reason"] == "TAX_MISMATCH"
    assert inv["amount_at_risk"] == pytest.approx(4.0)


def test_tax_within_tolerance_passes(cfg):
    f = make_frames([po_line()], [("G1", "PO-1", 1, 100)], [_inv(tax_amount=8.30)])
    inv, _ = _one(f, cfg)
    assert inv["status"] == "MATCHED"


def test_total_mismatch(cfg):
    f = make_frames([po_line()], [("G1", "PO-1", 1, 100)], [_inv(total_amount=150.0)])
    inv, _ = _one(f, cfg)
    assert "TOTAL_MISMATCH" in inv["reason_codes"]


def test_unordered_surcharge_line(cfg):
    f = make_frames([po_line()], [("G1", "PO-1", 1, 100)],
                    [{"invoice_id": "I1", "lines": [{"description": BOLT_INV, "qty": 100, "unit_price": 1.0},
                                                    {"description": "Expedited freight surcharge", "qty": 1,
                                                     "unit_price": 75.0}]}])
    inv, res = _one(f, cfg)
    assert inv["primary_reason"] == "UNMATCHED_LINE" and inv["amount_at_risk"] == pytest.approx(75.0)
    assert res.lines["line_status"].tolist() == ["MATCHED", "EXCEPTION"]


def test_duplicate_resubmission_is_held_and_not_consuming_qty(cfg):
    f = make_frames([po_line()], [("G1", "PO-1", 1, 100)],
                    [_inv(invoice_id="I1", invoice_number="KF-100"),
                     _inv(invoice_id="I2", invoice_number="KF100", invoice_date="2026-10-03")])
    res = run_match(f, cfg).invoices.set_index("invoice_id")
    assert res.loc["I1", "status"] == "MATCHED"
    assert res.loc["I2", "reason_codes"] == "DUPLICATE_INVOICE"
    assert res.loc["I2", "duplicate_of"] == "I1"


def test_processing_follows_invoice_date_not_file_order(cfg):
    f = make_frames([po_line()], [("G1", "PO-1", 1, 100)],
                    [_inv(invoice_id="LATE", invoice_number="N2", invoice_date="2026-10-20"),
                     _inv(invoice_id="EARLY", invoice_number="N1", invoice_date="2026-10-01")])
    res = run_match(f, cfg).invoices.set_index("invoice_id")
    assert res.loc["EARLY", "status"] == "MATCHED"
    assert res.loc["LATE", "primary_reason"] == "DUPLICATE_INVOICE"


def test_multiple_reasons_primary_follows_priority(cfg):
    f = make_frames([po_line()], [("G1", "PO-1", 1, 60)], [_inv(price=1.50)])
    inv, _ = _one(f, cfg)
    codes = inv["reason_codes"].split(";")
    assert {"QTY_OVER_RECEIPT", "PRICE_VARIANCE"} <= set(codes)
    assert inv["primary_reason"] == "QTY_OVER_RECEIPT"
    assert inv["amount_at_risk"] <= inv["total_amount"]


def test_missing_column_raises(cfg):
    f = make_frames([po_line()], [], [_inv()])
    f["invoice_lines"] = f["invoice_lines"].drop(columns=["unit_price"])
    with pytest.raises(ValueError, match="unit_price"):
        run_match(f, cfg)


def test_missing_table_raises(cfg):
    f = make_frames([po_line()], [], [_inv()])
    del f["goods_receipts"]
    with pytest.raises(ValueError, match="goods_receipts"):
        run_match(f, cfg)


def test_exceptions_property(cfg):
    f = make_frames([po_line()], [], [_inv()])
    res = run_match(f, cfg)
    assert isinstance(res.exceptions, pd.DataFrame) and len(res.exceptions) == 1
