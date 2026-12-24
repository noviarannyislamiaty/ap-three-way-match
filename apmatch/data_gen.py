"""Seeded synthetic AP data for a fictional manufacturer, with injected exceptions.

Writes vendors, purchase order lines, goods receipts, invoice headers, invoice lines and
a ground-truth file that records which exception (if any) was injected into each invoice.
The ground truth is used only to *score* the engine, never by the engine itself.
"""
from __future__ import annotations

import argparse
import random
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

VENDORS = [
    ("V100", "Kestrel Fasteners Co. (fictional)", "KF"),
    ("V200", "Brightmoor Steel Supply (fictional)", "BSS"),
    ("V300", "Oakline Packaging (fictional)", "OAK"),
    ("V400", "Tarn Valley Electrics (fictional)", "TVE"),
    ("V500", "Halcyon Hydraulics (fictional)", "HH"),
    ("V600", "Pinecrest Industrial Gases (fictional)", "PIG"),
]

# item_code, vendor, PO description, supplier invoice description, base price, tax rate
CATALOG = [
    ("FAS-001", "V100", "Hex bolt M8 x 40mm zinc plated", "BOLT HEX M8X40 ZN", 0.18, 0.08),
    ("FAS-002", "V100", "Flat washer M8 stainless steel", "WSHR FLAT M8 SS", 0.05, 0.08),
    ("FAS-003", "V100", "Nylon lock nut M10", "NUT LOCK NYL M10", 0.12, 0.08),
    ("FAS-004", "V100", "Socket head cap screw M6 x 20mm", "SCR SHCS M6X20 BLK", 0.15, 0.08),
    ("FAS-005", "V100", "Threaded rod M12 x 1m galvanised", "ROD THREADED M12 1M GALV", 3.40, 0.08),
    ("STL-001", "V200", "Cold rolled steel sheet 2mm 1250 x 2500", "SHT CRS 2MM 1250X2500", 96.00, 0.08),
    ("STL-002", "V200", "Aluminium round bar 25mm diameter 3m", "ALUM RND BAR 25 DIA 3M", 41.50, 0.08),
    ("STL-003", "V200", "Square steel tube 40 x 40 x 3mm 6m", "TUBE SQ STEEL 40X40X3 6M", 58.00, 0.08),
    ("STL-004", "V200", "Stainless steel plate 304 grade 5mm", "PLT SS 304 GRD 5MM", 210.00, 0.08),
    ("STL-005", "V200", "Galvanised angle iron 50 x 50mm 6m", "ANGLE IRON GALV 50X50 6M", 37.25, 0.08),
    ("PKG-001", "V300", "Corrugated shipping box 600 x 400 x 400", "BX CORR 600X400X400", 1.85, 0.0),
    ("PKG-002", "V300", "Stretch wrap film 500mm clear", "STRETCH FILM 500MM CLR", 14.20, 0.0),
    ("PKG-003", "V300", "Packing tape 48mm brown", "TP PACKING 48MM BROWN", 2.10, 0.0),
    ("PKG-004", "V300", "Wooden pallet 1200 x 1000 heat treated", "PALLET WOOD 1200X1000 HT", 18.50, 0.0),
    ("PKG-005", "V300", "Polyethylene foam sheet 10mm", "PE FOAM SHT 10MM", 6.75, 0.0),
    ("ELE-001", "V400", "Copper cable 2.5mm 3 core 100m", "CBL CU 2.5MM 3C 100M", 128.00, 0.08),
    ("ELE-002", "V400", "Industrial receptacle 32A 3 phase", "RCPT IND 32A 3PH", 44.90, 0.08),
    ("ELE-003", "V400", "LED high bay light 150W", "LIGHT LED HIGHBAY 150W", 89.00, 0.08),
    ("ELE-004", "V400", "Motor contactor 25A 24V coil", "CONTACTOR MOTOR 25A 24V", 52.30, 0.08),
    ("ELE-005", "V400", "Cable tie black 300mm pack of 100", "CABLE TIE BLK 300MM PK100", 7.40, 0.08),
    ("HYD-001", "V500", "Hydraulic hose assembly 1/2in 2m", "HOSE HYD ASSY 1/2IN 2M", 36.80, 0.08),
    ("HYD-002", "V500", "Hydraulic oil ISO 46 20 litre", "OIL HYD ISO46 20L", 74.00, 0.08),
    ("HYD-003", "V500", "Return line filter element 10 micron", "FLT ELEMENT RETURN 10MIC", 29.60, 0.08),
    ("HYD-004", "V500", "Double acting cylinder 63 bore 200 stroke", "CYL DBL ACTING 63 BORE 200 STROKE", 265.00, 0.08),
    ("HYD-005", "V500", "Ball bearing 6205 sealed", "BRG BALL 6205 2RS SEALED", 4.95, 0.08),
    ("GAS-001", "V600", "Argon welding gas cylinder 50L refill", "AR WELD GAS CYL 50L REFILL", 62.00, 0.08),
    ("GAS-002", "V600", "Oxygen cylinder 40L refill", "O2 CYL 40L REFILL", 38.50, 0.08),
    ("GAS-003", "V600", "Welding electrode 3.2mm E6013 5kg", "ELEC WELD 3.2MM E6013 5KG", 23.90, 0.08),
    ("GAS-004", "V600", "Gas regulator argon flowmeter", "REG ARGON FLOWMETER", 71.00, 0.08),
    ("GAS-005", "V600", "Carbon dioxide cylinder 30kg refill", "CO2 CYL 30KG REFILL", 45.00, 0.08),
]

SCENARIO_WEIGHTS = {
    "clean": 0.55,
    "partial_delivery": 0.10,
    "price_variance": 0.07,
    "short_ship": 0.06,
    "missing_receipt": 0.05,
    "wrong_vendor": 0.05,
    "tax_mismatch": 0.06,
    "unordered_item": 0.06,
}
DUPLICATE_RATE = 0.07  # share of clean invoices that get re-submitted

INJECTION_TO_REASON = {
    "price_variance": "PRICE_VARIANCE",
    "short_ship": "QTY_OVER_RECEIPT",
    "missing_receipt": "MISSING_RECEIPT",
    "wrong_vendor": "VENDOR_MISMATCH",
    "tax_mismatch": "TAX_MISMATCH",
    "unordered_item": "UNMATCHED_LINE",
    "duplicate": "DUPLICATE_INVOICE",
}

QTY_CHOICES = [10, 20, 24, 25, 40, 50, 60, 80, 100, 120, 150, 200, 250, 300, 400, 500]


def _r2(x: float) -> float:
    return float(round(x + 1e-9, 2))


def generate(n_pos: int = 160, seed: int = 42) -> dict[str, pd.DataFrame]:
    rng = random.Random(seed)
    items_by_vendor: dict[str, list[tuple]] = {}
    for item in CATALOG:
        items_by_vendor.setdefault(item[1], []).append(item)
    vendor_prefix = {v[0]: v[2] for v in VENDORS}

    po_rows, gr_rows, inv_headers, inv_lines, truth = [], [], [], [], []
    inv_seq, gr_seq = 1, 1
    inv_number_seq = {v[0]: rng.randint(10000, 60000) for v in VENDORS}
    clean_invoices: list[tuple[dict, list[dict]]] = []
    scenarios = list(SCENARIO_WEIGHTS)
    weights = [SCENARIO_WEIGHTS[s] for s in scenarios]

    def next_invoice_number(vendor_id: str) -> str:
        inv_number_seq[vendor_id] += rng.randint(1, 9)
        return f"{vendor_prefix[vendor_id]}-{inv_number_seq[vendor_id]}"

    def add_invoice(po: dict, vendor_id: str, lines: list[dict], inv_date: date,
                    label: str, tax_override: float | None = None) -> tuple[dict, list[dict]]:
        nonlocal inv_seq
        inv_id = f"AP-{inv_seq:06d}"
        inv_seq += 1
        net = 0.0
        tax = 0.0
        out_lines = []
        for k, ln in enumerate(lines, start=1):
            amount = _r2(ln["qty"] * ln["unit_price"])
            net += amount
            tax += amount * ln["tax_rate"]
            out_lines.append({
                "invoice_id": inv_id, "line_no": k, "vendor_part": ln["vendor_part"],
                "description": ln["description"], "qty": ln["qty"], "unit_price": ln["unit_price"],
            })
        tax = _r2(tax) if tax_override is None else tax_override
        header = {
            "invoice_id": inv_id, "invoice_number": next_invoice_number(vendor_id),
            "vendor_id": vendor_id, "po_number": po["po_number"],
            "invoice_date": inv_date.isoformat(), "net_amount": _r2(net),
            "tax_amount": tax, "total_amount": _r2(net + tax),
        }
        inv_headers.append(header)
        inv_lines.extend(out_lines)
        truth.append({"invoice_id": inv_id, "injected": label, "po_number": po["po_number"]})
        return header, out_lines

    for p in range(n_pos):
        vendor_id = rng.choice(VENDORS)[0]
        po_number = f"PO-{450000 + p}"
        po_date = date(2026, 9, 1) + timedelta(days=rng.randint(0, 75))
        chosen = rng.sample(items_by_vendor[vendor_id], rng.randint(1, 4))
        lines = []
        for ln_no, item in enumerate(chosen, start=1):
            code, _, po_desc, inv_desc, base, rate = item
            qty = rng.choice(QTY_CHOICES)
            price = _r2(base * rng.uniform(0.95, 1.05))
            row = {"po_number": po_number, "vendor_id": vendor_id, "po_date": po_date.isoformat(),
                   "line_no": ln_no, "item_code": code, "description": po_desc,
                   "qty_ordered": qty, "unit_price": price, "tax_rate": rate}
            po_rows.append(row)
            lines.append({**row, "inv_desc": inv_desc})
        po = {"po_number": po_number, "vendor_id": vendor_id}
        scenario = rng.choices(scenarios, weights=weights)[0]
        if scenario == "partial_delivery" and all(l["qty_ordered"] < 10 for l in lines):
            scenario = "clean"

        gr_date = po_date + timedelta(days=rng.randint(5, 20))

        def receipt(qtys: dict[int, float], when: date) -> None:
            nonlocal gr_seq
            gr_number = f"GR-{700000 + gr_seq}"
            gr_seq += 1
            for l in lines:
                q = qtys.get(l["line_no"], 0)
                if q > 0:
                    gr_rows.append({"gr_number": gr_number, "po_number": po_number,
                                    "line_no": l["line_no"], "item_code": l["item_code"],
                                    "qty_received": q, "receipt_date": when.isoformat()})

        def invoice_lines_for(qtys: dict[int, float], price_noise: bool = True) -> list[dict]:
            out = []
            for l in lines:
                q = qtys.get(l["line_no"], 0)
                if q <= 0:
                    continue
                price = l["unit_price"]
                if price_noise and rng.random() < 0.2:
                    # small, within-tolerance rounding drift (<=0.5% and <= $40 per line)
                    bump = min(price * 0.005, 40.0 / q)
                    price = _r2(price + bump)
                out.append({"description": l["inv_desc"], "vendor_part": f"{vendor_prefix[vendor_id]}{l['item_code'][-3:]}{l['item_code'][:3]}",
                            "qty": q, "unit_price": price, "tax_rate": l["tax_rate"]})
            rng.shuffle(out)
            return out

        full = {l["line_no"]: l["qty_ordered"] for l in lines}
        inv_date = gr_date + timedelta(days=rng.randint(0, 10))

        if scenario == "partial_delivery":
            first = {k: int(round(v * rng.uniform(0.55, 0.7))) for k, v in full.items()}
            second = {k: full[k] - first[k] for k in full}
            gr2_date = gr_date + timedelta(days=rng.randint(7, 15))
            receipt(first, gr_date)
            receipt(second, gr2_date)
            add_invoice(po, vendor_id, invoice_lines_for(first), inv_date, "partial_delivery")
            add_invoice(po, vendor_id, invoice_lines_for(second),
                        max(inv_date, gr2_date) + timedelta(days=rng.randint(0, 5)), "partial_delivery")
            continue

        if scenario == "missing_receipt":
            add_invoice(po, vendor_id, invoice_lines_for(full), inv_date, "missing_receipt")
            continue

        if scenario == "short_ship":
            target = rng.choice(lines)
            received = dict(full)
            received[target["line_no"]] = max(1, int(full[target["line_no"]] * rng.uniform(0.5, 0.9)))
            receipt(received, gr_date)
            add_invoice(po, vendor_id, invoice_lines_for(full), inv_date, "short_ship")
            continue

        # every remaining scenario has a complete receipt (sometimes in two drops)
        if rng.random() < 0.15 and all(v >= 2 for v in full.values()):
            half = {k: v // 2 for k, v in full.items()}
            receipt(half, gr_date)
            receipt({k: full[k] - half[k] for k in full}, gr_date + timedelta(days=2))
        else:
            receipt(full, gr_date)

        inv = invoice_lines_for(full)
        if scenario == "price_variance":
            idx = rng.randrange(len(inv))
            ln = inv[idx]
            factor = rng.uniform(1.06, 1.18)
            ln["unit_price"] = _r2(max(ln["unit_price"] * factor, ln["unit_price"] + 60.0 / ln["qty"] + 0.01))
            add_invoice(po, vendor_id, inv, inv_date, "price_variance")
        elif scenario == "wrong_vendor":
            other = rng.choice([v[0] for v in VENDORS if v[0] != vendor_id])
            add_invoice(po, other, inv, inv_date, "wrong_vendor")
        elif scenario == "tax_mismatch":
            net = sum(_r2(l["qty"] * l["unit_price"]) for l in inv)
            correct = _r2(sum(_r2(l["qty"] * l["unit_price"]) * l["tax_rate"] for l in inv))
            wrong = _r2(correct + max(1.0, net * 0.02))
            add_invoice(po, vendor_id, inv, inv_date, "tax_mismatch", tax_override=wrong)
        elif scenario == "unordered_item":
            fee = rng.choice(["Expedited freight surcharge", "Fuel surcharge Q4", "Small order handling fee"])
            inv.append({"description": fee, "vendor_part": "FEE", "qty": 1,
                        "unit_price": _r2(rng.uniform(45, 380)), "tax_rate": 0.08})
            add_invoice(po, vendor_id, inv, inv_date, "unordered_item")
        else:
            header, out_lines = add_invoice(po, vendor_id, inv, inv_date, "clean")
            clean_invoices.append((header, out_lines))

    # duplicates: re-submit some clean invoices (number re-formatted, or a fresh number)
    n_dup = max(1, int(round(len(clean_invoices) * DUPLICATE_RATE)))
    for header, out_lines in rng.sample(clean_invoices, n_dup):
        inv_id = f"AP-{inv_seq:06d}"
        inv_seq += 1
        style = rng.choice(["reformat", "reformat", "new_number"])
        if style == "reformat":
            prefix, num = header["invoice_number"].split("-")
            number = rng.choice([f"{prefix}{num}", f"{prefix.lower()}-0{num}", f"{prefix} {num}"])
        else:
            number = next_invoice_number(header["vendor_id"])
        dup_date = date.fromisoformat(header["invoice_date"]) + timedelta(days=rng.randint(0, 12))
        inv_headers.append({**header, "invoice_id": inv_id, "invoice_number": number,
                            "invoice_date": dup_date.isoformat()})
        inv_lines.extend({**l, "invoice_id": inv_id} for l in out_lines)
        truth.append({"invoice_id": inv_id, "injected": "duplicate", "po_number": header["po_number"]})

    vendors = pd.DataFrame([{"vendor_id": v, "vendor_name": n, "invoice_prefix": pfx} for v, n, pfx in VENDORS])
    return {
        "vendors": vendors,
        "purchase_orders": pd.DataFrame(po_rows),
        "goods_receipts": pd.DataFrame(gr_rows),
        "invoice_headers": pd.DataFrame(inv_headers),
        "invoice_lines": pd.DataFrame(inv_lines),
        "ground_truth": pd.DataFrame(truth),
    }


def write(frames: dict[str, pd.DataFrame], out_dir: str | Path) -> Path:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for name, df in frames.items():
        df.to_csv(out / f"{name}.csv", index=False)
    return out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Generate synthetic AP data")
    ap.add_argument("--n-pos", type=int, default=160)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "data"))
    args = ap.parse_args(argv)
    frames = generate(args.n_pos, args.seed)
    write(frames, args.out)
    print({k: len(v) for k, v in frames.items()})


if __name__ == "__main__":
    main()
