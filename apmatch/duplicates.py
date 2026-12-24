"""Duplicate-invoice detection.

Two rules, applied in invoice-date order against invoices already accepted:
1. exact: same vendor and the same *normalised* invoice number
   ("KF-12345", "KF12345", "kf-012345" and "KF 12345" all normalise to "KF12345");
2. probable: same vendor, same PO, same total (within amount_tolerance) and an
   invoice date within window_days, even when the number is different (re-keyed resubmission).
"""
from __future__ import annotations

import re
from datetime import date


def normalize_invoice_number(number: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]", "", str(number or "")).upper()
    return re.sub(r"(?<![0-9])0+(?=[0-9])", "", s)


class DuplicateDetector:
    def __init__(self, cfg: dict):
        self.window = int(cfg["duplicates"]["window_days"])
        self.tol = float(cfg["duplicates"]["amount_tolerance"])
        self._by_number: dict[tuple[str, str], str] = {}
        self._records: list[dict] = []

    def check(self, header: dict) -> tuple[str | None, str | None]:
        """Return (duplicate_of_invoice_id, rule) or (None, None). Does not register."""
        key = (str(header["vendor_id"]), normalize_invoice_number(header["invoice_number"]))
        if key in self._by_number:
            return self._by_number[key], "exact_number"
        d = date.fromisoformat(str(header["invoice_date"])[:10])
        for rec in self._records:
            if (rec["vendor_id"] == str(header["vendor_id"]) and rec["po_number"] == str(header["po_number"])
                    and abs(rec["total"] - float(header["total_amount"])) <= self.tol
                    and abs((d - rec["date"]).days) <= self.window):
                return rec["invoice_id"], "same_amount_po_window"
        return None, None

    def register(self, header: dict) -> None:
        key = (str(header["vendor_id"]), normalize_invoice_number(header["invoice_number"]))
        self._by_number.setdefault(key, str(header["invoice_id"]))
        self._records.append({
            "invoice_id": str(header["invoice_id"]), "vendor_id": str(header["vendor_id"]),
            "po_number": str(header["po_number"]), "total": float(header["total_amount"]),
            "date": date.fromisoformat(str(header["invoice_date"])[:10]),
        })
