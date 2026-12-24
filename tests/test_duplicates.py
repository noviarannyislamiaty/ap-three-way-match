from apmatch.duplicates import DuplicateDetector, normalize_invoice_number


def test_number_normalisation_variants():
    for v in ["KF-12345", "KF12345", "kf-012345", "KF 12345", " kf/12345 "]:
        assert normalize_invoice_number(v) == "KF12345"


def test_different_numbers_stay_different():
    assert normalize_invoice_number("KF-12345") != normalize_invoice_number("KF-12346")


def _h(i, number, total=100.0, date="2026-10-01", vendor="V1", po="PO-1"):
    return {"invoice_id": i, "invoice_number": number, "vendor_id": vendor, "po_number": po,
            "invoice_date": date, "total_amount": total}


def test_exact_duplicate_detected(cfg):
    d = DuplicateDetector(cfg)
    d.register(_h("A", "KF-100"))
    assert d.check(_h("B", "kf100", total=55.0)) == ("A", "exact_number")


def test_same_number_other_vendor_is_not_duplicate(cfg):
    d = DuplicateDetector(cfg)
    d.register(_h("A", "INV-1"))
    assert d.check(_h("B", "INV-1", vendor="V2", total=55.0)) == (None, None)


def test_probable_duplicate_same_amount_po_window(cfg):
    d = DuplicateDetector(cfg)
    d.register(_h("A", "KF-100", total=500.0))
    assert d.check(_h("B", "KF-999", total=500.0, date="2026-10-10")) == ("A", "same_amount_po_window")


def test_same_amount_outside_window_not_duplicate(cfg):
    d = DuplicateDetector(cfg)
    d.register(_h("A", "KF-100", total=500.0))
    assert d.check(_h("B", "KF-999", total=500.0, date="2026-12-30")) == (None, None)


def test_same_amount_different_po_not_duplicate(cfg):
    d = DuplicateDetector(cfg)
    d.register(_h("A", "KF-100", total=500.0))
    assert d.check(_h("B", "KF-999", total=500.0, po="PO-2")) == (None, None)
