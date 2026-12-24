from fastapi.testclient import TestClient

from apmatch.api import app

client = TestClient(app)

PO = [{"po_number": "PO-9", "vendor_id": "V1", "line_no": 1, "description": "Ball bearing 6205 sealed",
       "qty_ordered": 50, "unit_price": 5.0, "tax_rate": 0.08}]


def _invoice(price=5.0, vendor="V1", qty=50):
    net = round(qty * price, 2)
    return {"invoice_id": "X1", "invoice_number": "HH-1", "vendor_id": vendor, "po_number": "PO-9",
            "invoice_date": "2026-11-01", "tax_amount": round(net * 0.08, 2),
            "total_amount": round(net * 1.08, 2),
            "lines": [{"line_no": 1, "description": "BRG BALL 6205 2RS SEALED", "qty": qty, "unit_price": price}]}


def test_health():
    assert client.get("/health").json()["status"] == "ok"


def test_match_clean():
    r = client.post("/match", json={"purchase_orders": PO, "invoices": [_invoice()],
                                    "goods_receipts": [{"gr_number": "G", "po_number": "PO-9", "line_no": 1,
                                                        "qty_received": 50}]})
    assert r.status_code == 200
    body = r.json()
    assert body["invoices"][0]["status"] == "MATCHED"
    assert body["summary"]["match_rate"] == 1.0


def test_match_missing_receipt_has_explanation():
    r = client.post("/match", json={"purchase_orders": PO, "invoices": [_invoice()]})
    inv = r.json()["invoices"][0]
    assert inv["primary_reason"] == "MISSING_RECEIPT"
    assert "goods receipt" in inv["explanation"]


def test_config_override_changes_outcome():
    payload = {"purchase_orders": PO, "invoices": [_invoice(price=5.20)],
               "goods_receipts": [{"gr_number": "G", "po_number": "PO-9", "line_no": 1, "qty_received": 50}]}
    strict = client.post("/match", json=payload).json()["invoices"][0]["status"]
    loose = client.post("/match", json={**payload, "config_overrides": {"price": {"max_pct_over": 0.05}}}).json()
    assert strict == "EXCEPTION" and loose["invoices"][0]["status"] == "MATCHED_TOLERANCE"


def test_invalid_override_returns_422():
    r = client.post("/match", json={"purchase_orders": PO, "invoices": [_invoice()],
                                    "config_overrides": {"price": {"max_pct_over": 3}}})
    assert r.status_code == 422


def test_negative_qty_rejected():
    r = client.post("/match", json={"purchase_orders": PO, "invoices": [_invoice(qty=-1)]})
    assert r.status_code == 422


def test_empty_invoices_rejected():
    assert client.post("/match", json={"purchase_orders": PO, "invoices": []}).status_code == 422
