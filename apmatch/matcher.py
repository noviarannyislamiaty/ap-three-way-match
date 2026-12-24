"""Core 3-way match: purchase order vs goods receipt vs supplier invoice."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from .duplicates import DuplicateDetector
from .fuzzy import match_lines
from .routing import primary_reason, route

REQUIRED_COLUMNS = {
    "purchase_orders": ["po_number", "vendor_id", "line_no", "description", "qty_ordered", "unit_price", "tax_rate"],
    "goods_receipts": ["gr_number", "po_number", "line_no", "qty_received"],
    "invoice_headers": ["invoice_id", "invoice_number", "vendor_id", "po_number", "invoice_date",
                        "tax_amount", "total_amount"],
    "invoice_lines": ["invoice_id", "line_no", "description", "qty", "unit_price"],
}

HOLD_CODES = {"DUPLICATE_INVOICE", "NO_PO", "VENDOR_MISMATCH"}  # whole invoice at risk


@dataclass
class MatchResult:
    invoices: pd.DataFrame
    lines: pd.DataFrame

    @property
    def exceptions(self) -> pd.DataFrame:
        return self.invoices[self.invoices["status"] == "EXCEPTION"].copy()


def load_frames(data_dir: str | Path) -> dict[str, pd.DataFrame]:
    d = Path(data_dir)
    frames = {}
    for name in ["vendors", "purchase_orders", "goods_receipts", "invoice_headers", "invoice_lines", "ground_truth"]:
        path = d / f"{name}.csv"
        if path.exists():
            frames[name] = pd.read_csv(path, dtype={"invoice_number": str})
    return frames


def validate_frames(frames: dict[str, pd.DataFrame]) -> None:
    for name, cols in REQUIRED_COLUMNS.items():
        if name not in frames:
            raise ValueError(f"missing table: {name}")
        missing = [c for c in cols if c not in frames[name].columns]
        if missing:
            raise ValueError(f"table {name} is missing columns: {missing}")


def _r2(x: float) -> float:
    return float(round(float(x) + 1e-9, 2))


def run_match(frames: dict[str, pd.DataFrame], cfg: dict) -> MatchResult:
    validate_frames(frames)
    po = frames["purchase_orders"]
    gr = frames["goods_receipts"]
    headers = frames["invoice_headers"].copy()
    inv_lines = frames["invoice_lines"]
    vendor_names = {}
    if "vendors" in frames and len(frames["vendors"]):
        vendor_names = dict(zip(frames["vendors"]["vendor_id"].astype(str), frames["vendors"]["vendor_name"]))

    price_cfg, qty_cfg, tax_cfg = cfg["price"], cfg["quantity"], cfg["tax"]
    po_by_number = {k: g.sort_values("line_no").to_dict("records") for k, g in po.groupby("po_number")}
    received = gr.groupby(["po_number", "line_no"])["qty_received"].sum().to_dict() if len(gr) else {}
    lines_by_inv = {k: g.sort_values("line_no").to_dict("records") for k, g in inv_lines.groupby("invoice_id")}
    invoiced_so_far: dict[tuple, float] = {}

    headers["_d"] = pd.to_datetime(headers["invoice_date"])
    headers = headers.sort_values(["_d", "invoice_id"]).drop(columns="_d")
    detector = DuplicateDetector(cfg)
    inv_out, line_out = [], []

    for h in headers.to_dict("records"):
        inv_id = str(h["invoice_id"])
        ilines = lines_by_inv.get(inv_id, [])
        total = float(h["total_amount"])
        codes: list[str] = []
        details: list[str] = []
        risk = 0.0
        tolerance_hit = False
        dup_of, dup_rule = detector.check(h)

        if dup_of:
            codes.append("DUPLICATE_INVOICE")
            details.append(f"duplicate of {dup_of} ({dup_rule})")
            for il in ilines:
                line_out.append({
                    "invoice_id": inv_id, "inv_line_no": il["line_no"], "inv_description": il["description"],
                    "po_line_no": None, "po_description": None, "desc_score": None,
                    "inv_qty": il["qty"], "received_available": None, "po_qty_open": None,
                    "inv_unit_price": il["unit_price"], "po_unit_price": None, "price_var_pct": None,
                    "line_amount": _r2(il["qty"] * il["unit_price"]), "line_status": "HELD",
                    "line_reasons": "DUPLICATE_INVOICE", "line_at_risk": 0.0})
        else:
            detector.register(h)
            po_lines = po_by_number.get(str(h["po_number"]))
            expected_tax = 0.0
            net = 0.0
            if po_lines is None:
                codes.append("NO_PO")
                details.append(f"PO {h['po_number']} not found")
                po_lines = []
            elif str(po_lines[0]["vendor_id"]) != str(h["vendor_id"]):
                codes.append("VENDOR_MISMATCH")
                details.append(f"invoice vendor {h['vendor_id']} but PO vendor {po_lines[0]['vendor_id']}")

            open_lines = []
            for pl in po_lines:
                key = (pl["po_number"], pl["line_no"])
                open_lines.append({**pl, "qty_open": float(pl["qty_ordered"]) - invoiced_so_far.get(key, 0.0)})
            assignment = match_lines(ilines, open_lines, cfg)

            for a in assignment:
                il = ilines[a["inv_index"]]
                qty, price = float(il["qty"]), float(il["unit_price"])
                amount = _r2(qty * price)
                net += amount
                lreasons: list[str] = []
                lrisk = 0.0
                lstatus = "MATCHED"
                row = {"invoice_id": inv_id, "inv_line_no": il["line_no"], "inv_description": il["description"],
                       "desc_score": a["desc_score"], "inv_qty": qty, "inv_unit_price": price,
                       "line_amount": amount}
                if a["po_index"] is None:
                    lreasons.append("UNMATCHED_LINE")
                    lrisk = amount
                    expected_tax += amount * float(tax_cfg["default_rate"])
                    row.update({"po_line_no": None, "po_description": None, "received_available": None,
                                "po_qty_open": None, "po_unit_price": None, "price_var_pct": None})
                    details.append(f"line {il['line_no']} '{il['description']}' matches no PO line")
                else:
                    pl = open_lines[a["po_index"]]
                    key = (pl["po_number"], pl["line_no"])
                    rec_total = float(received.get(key, 0.0))
                    already = invoiced_so_far.get(key, 0.0)
                    avail = rec_total - already
                    po_price = float(pl["unit_price"])
                    expected_tax += amount * float(pl["tax_rate"])
                    qty_tol = max(float(qty_cfg["max_units_over_receipt"]),
                                  float(qty_cfg["max_pct_over_receipt"]) * max(avail, 0))
                    qty_risk = 0.0
                    if rec_total <= 0:
                        lreasons.append("MISSING_RECEIPT")
                        qty_risk = amount
                        details.append(f"line {il['line_no']}: no goods receipt for {pl['po_number']}/{pl['line_no']}")
                    elif qty > avail + qty_tol:
                        lreasons.append("QTY_OVER_RECEIPT")
                        qty_risk = (qty - max(avail, 0)) * price
                        details.append(f"line {il['line_no']}: invoiced {qty:g} but only {max(avail, 0):g} received and not yet invoiced")
                    if qty > pl["qty_open"] + 1e-9:
                        lreasons.append("QTY_OVER_PO")
                        qty_risk = max(qty_risk, (qty - max(pl["qty_open"], 0)) * price)
                        details.append(f"line {il['line_no']}: invoiced {qty:g} exceeds open PO qty {pl['qty_open']:g}")
                    diff = price - po_price
                    pct = diff / po_price if po_price else 0.0
                    price_risk = 0.0
                    if diff > 0.00001:
                        over = diff * qty
                        if pct > float(price_cfg["max_pct_over"]) or over > float(price_cfg["max_abs_over_line"]):
                            lreasons.append("PRICE_VARIANCE")
                            price_risk = over
                            details.append(f"line {il['line_no']}: unit price {price:.2f} vs PO {po_price:.2f} (+{pct:.1%}, ${over:,.2f})")
                        else:
                            lstatus = "MATCHED_TOLERANCE"
                    elif diff < -0.00001 and price_cfg.get("flag_under_price"):
                        lreasons.append("PRICE_VARIANCE")
                    lrisk = min(amount, qty_risk + price_risk)
                    invoiced_so_far[key] = already + qty
                    row.update({"po_line_no": pl["line_no"], "po_description": pl["description"],
                                "received_available": avail, "po_qty_open": pl["qty_open"],
                                "po_unit_price": po_price, "price_var_pct": round(pct, 4)})
                if lreasons:
                    lstatus = "EXCEPTION"
                if lstatus == "MATCHED_TOLERANCE":
                    tolerance_hit = True
                for c in lreasons:
                    if c not in codes:
                        codes.append(c)
                risk += lrisk
                row.update({"line_status": lstatus, "line_reasons": ";".join(lreasons), "line_at_risk": _r2(lrisk)})
                line_out.append(row)

            tax_diff = float(h["tax_amount"]) - expected_tax
            if abs(tax_diff) > float(tax_cfg["max_abs_diff"]):
                codes.append("TAX_MISMATCH")
                risk += max(tax_diff, 0.0)
                details.append(f"tax {float(h['tax_amount']):,.2f} vs expected {expected_tax:,.2f}")
            if ilines and abs(total - (net + float(h["tax_amount"]))) > float(cfg["header"]["max_total_diff"]):
                codes.append("TOTAL_MISMATCH")
                details.append(f"header total {total:,.2f} != lines {net:,.2f} + tax {float(h['tax_amount']):,.2f}")
                risk += max(total - (net + float(h["tax_amount"])), 0.0)

        if HOLD_CODES & set(codes):
            risk = total
        risk = min(_r2(risk), total)
        status = "EXCEPTION" if codes else ("MATCHED_TOLERANCE" if tolerance_hit else "MATCHED")
        routing = route(status, codes, total, risk, cfg)
        inv_out.append({
            "invoice_id": inv_id, "invoice_number": h["invoice_number"], "vendor_id": h["vendor_id"],
            "vendor_name": vendor_names.get(str(h["vendor_id"]), ""), "po_number": h["po_number"],
            "invoice_date": h["invoice_date"], "total_amount": total, "status": status,
            "reason_codes": ";".join(codes), "primary_reason": primary_reason(codes, cfg),
            "amount_at_risk": risk if status == "EXCEPTION" else 0.0, "duplicate_of": dup_of or "",
            "details": " | ".join(details), **routing,
        })

    inv_cols = ["invoice_id", "invoice_number", "vendor_id", "vendor_name", "po_number", "invoice_date",
                "total_amount", "status", "reason_codes", "primary_reason", "amount_at_risk", "duplicate_of",
                "details", "route_to", "approval_level", "escalate"]
    line_cols = ["invoice_id", "inv_line_no", "inv_description", "po_line_no", "po_description", "desc_score",
                 "inv_qty", "received_available", "po_qty_open", "inv_unit_price", "po_unit_price",
                 "price_var_pct", "line_amount", "line_status", "line_reasons", "line_at_risk"]
    return MatchResult(pd.DataFrame(inv_out, columns=inv_cols), pd.DataFrame(line_out, columns=line_cols))
