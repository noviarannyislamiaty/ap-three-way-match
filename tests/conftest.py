import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from apmatch.config import load_config  # noqa: E402


@pytest.fixture
def cfg():
    return load_config()


def make_frames(po_lines, receipts, invoices, vendors=None):
    """invoices: list of dicts with header fields + 'lines' list. Tax/total computed if omitted."""
    headers, lines = [], []
    for inv in invoices:
        ilines = inv["lines"]
        net = round(sum(round(l["qty"] * l["unit_price"], 2) for l in ilines), 2)
        rate = inv.get("rate", 0.08)
        tax = inv.get("tax_amount", round(net * rate, 2))
        h = {"invoice_id": inv["invoice_id"], "invoice_number": inv.get("invoice_number", inv["invoice_id"]),
             "vendor_id": inv.get("vendor_id", "V1"), "po_number": inv.get("po_number", "PO-1"),
             "invoice_date": inv.get("invoice_date", "2026-10-01"), "tax_amount": tax,
             "total_amount": inv.get("total_amount", round(net + tax, 2))}
        headers.append(h)
        for k, l in enumerate(ilines, start=1):
            lines.append({"invoice_id": inv["invoice_id"], "line_no": k, "vendor_part": "", **l})
    return {
        "purchase_orders": pd.DataFrame(po_lines),
        "goods_receipts": pd.DataFrame(receipts, columns=["gr_number", "po_number", "line_no", "qty_received"]),
        "invoice_headers": pd.DataFrame(headers),
        "invoice_lines": pd.DataFrame(lines),
        "vendors": pd.DataFrame(vendors or [{"vendor_id": "V1", "vendor_name": "Test Vendor (fictional)"},
                                            {"vendor_id": "V2", "vendor_name": "Other Vendor (fictional)"}]),
    }


def po_line(line_no=1, desc="Hex bolt M8 x 40mm zinc plated", qty=100, price=1.00, rate=0.08, po="PO-1", vendor="V1"):
    return {"po_number": po, "vendor_id": vendor, "po_date": "2026-09-01", "line_no": line_no,
            "item_code": f"IT-{line_no}", "description": desc, "qty_ordered": qty, "unit_price": price,
            "tax_rate": rate}


@pytest.fixture
def builders():
    return {"frames": make_frames, "po_line": po_line}
