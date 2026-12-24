from apmatch.routing import primary_reason, route


def test_auto_approve_small_clean(cfg):
    r = route("MATCHED", [], 900.0, 0.0, cfg)
    assert r["approval_level"] == "AUTO"


def test_manager_band(cfg):
    assert route("MATCHED_TOLERANCE", [], 20000.0, 0.0, cfg)["route_to"] == "Department Manager"


def test_controller_band(cfg):
    assert route("MATCHED", [], 90000.0, 0.0, cfg)["approval_level"] == "CONTROLLER"


def test_boundary_is_inclusive(cfg):
    assert route("MATCHED", [], 10000.0, 0.0, cfg)["approval_level"] == "AUTO"


def test_exception_goes_to_reason_queue(cfg):
    r = route("EXCEPTION", ["PRICE_VARIANCE"], 500.0, 40.0, cfg)
    assert r["route_to"] == "Procurement Buyer" and not r["escalate"]


def test_high_risk_exception_escalates(cfg):
    r = route("EXCEPTION", ["VENDOR_MISMATCH"], 60000.0, 60000.0, cfg)
    assert r["escalate"] and r["route_to"].endswith("Finance Controller")


def test_primary_reason_priority_and_unknown_codes(cfg):
    assert primary_reason(["TAX_MISMATCH", "DUPLICATE_INVOICE"], cfg) == "DUPLICATE_INVOICE"
    assert primary_reason(["SOMETHING_NEW", "TAX_MISMATCH"], cfg) == "TAX_MISMATCH"
    assert primary_reason([], cfg) == ""
