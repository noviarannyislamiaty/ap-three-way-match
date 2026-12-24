"""Line-level fuzzy matching of supplier invoice descriptions to PO descriptions.

Suppliers rarely echo the buyer's wording: "Hex bolt M8 x 40mm zinc plated" on the PO
becomes "BOLT HEX M8X40 ZN" on the invoice. We normalise both sides (case, punctuation,
units, common trade abbreviations), then blend a token-set Jaccard score with a
character-level ratio on the sorted tokens.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

import numpy as np
from scipy.optimize import linear_sum_assignment

ABBREVIATIONS = {
    "zn": "zinc", "znpl": "zinc", "ss": "stainless", "sst": "stainless", "blt": "bolt",
    "scr": "screw", "wshr": "washer", "wsh": "washer", "brg": "bearing", "assy": "assembly",
    "alum": "aluminium", "aluminum": "aluminium", "al": "aluminium", "galv": "galvanised",
    "galvanized": "galvanised", "dia": "diameter", "sht": "sheet", "ctn": "carton",
    "pk": "pack", "pkt": "pack", "cbl": "cable", "flt": "filter", "hyd": "hydraulic",
    "lub": "lubricant", "lube": "lubricant", "blk": "black", "wht": "white", "gry": "grey",
    "gray": "grey", "cu": "copper", "rcpt": "receptacle", "conn": "connector",
    "cyl": "cylinder", "regs": "regulator", "reg": "regulator", "gsk": "gasket",
    "plt": "plate", "rnd": "round", "sq": "square", "hdpe": "polyethylene",
    "pe": "polyethylene", "corr": "corrugated", "bx": "box", "tp": "tape",
    "grd": "grade", "nyl": "nylon", "ins": "insulated", "elec": "electrode",
    "weld": "welding", "o2": "oxygen", "co2": "carbon dioxide", "ar": "argon",
    "shcs": "socket head cap screw", "ind": "industrial", "3ph": "3 phase", "1ph": "1 phase",
    "3c": "3 core", "ht": "heat treated", "clr": "clear", "dbl": "double",
    "2rs": "sealed", "highbay": "high bay", "flowmtr": "flowmeter",
    "crs": "cold rolled steel", "litre": "l", "liter": "l", "litres": "l", "micron": "mic",
    "plated": "", "pcs": "", "ea": "", "each": "", "qty": "",
}
STOPWORDS = {"x", "mm", "the", "of", "with", "w", "and", "for", "a", "in", "type", ""}

_unit_re = re.compile(r"(\d)(mm|cm|kg|g|ml|l|m|v|w|a|bar|psi|in|mic)\b")
_prefix_num_re = re.compile(r"\b(iso|pk|no)(\d)")
_dim_re = re.compile(r"(\d)\s*x\s*(\d)")


def normalize(text: str) -> list[str]:
    """Return a list of canonical tokens for a free-text item description."""
    if text is None:
        return []
    s = str(text).lower()
    s = s.replace("w/", "with ")
    s = _dim_re.sub(r"\1 \2", s)
    s = _dim_re.sub(r"\1 \2", s)  # second pass for 3-part dims like 10x20x30
    s = _unit_re.sub(r"\1 \2", s)
    s = _prefix_num_re.sub(r"\1 \2", s)
    s = re.sub(r"[^a-z0-9\. ]+", " ", s)
    s = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", s)
    tokens: list[str] = []
    for tok in s.split():
        mapped = ABBREVIATIONS.get(tok, tok)
        for part in mapped.split():
            if part not in STOPWORDS:
                tokens.append(part)
    return tokens


def description_similarity(a: str, b: str) -> float:
    """Similarity in [0, 1] between two item descriptions."""
    ta, tb = normalize(a), normalize(b)
    if not ta or not tb:
        return 0.0
    sa, sb = set(ta), set(tb)
    jaccard = len(sa & sb) / len(sa | sb)
    overlap = len(sa & sb) / min(len(sa), len(sb))
    ratio = SequenceMatcher(None, " ".join(sorted(sa)), " ".join(sorted(sb))).ratio()
    return round(0.4 * jaccard + 0.3 * overlap + 0.3 * ratio, 4)


def _closeness(x: float, y: float) -> float:
    if x <= 0 and y <= 0:
        return 1.0
    return max(0.0, 1.0 - abs(x - y) / max(abs(x), abs(y)))


def match_lines(invoice_lines: list[dict], po_lines: list[dict], cfg: dict) -> list[dict]:
    """Assign invoice lines to PO lines (one-to-one) maximising a blended score.

    invoice_lines: dicts with description, qty, unit_price
    po_lines: dicts with description, qty_open (or qty), unit_price
    Returns one dict per invoice line: {inv_index, po_index or None, desc_score, score}.
    """
    w = cfg["fuzzy"]["weights"]
    threshold = float(cfg["fuzzy"]["min_description_score"])
    n, m = len(invoice_lines), len(po_lines)
    if n == 0:
        return []
    if m == 0:
        return [{"inv_index": i, "po_index": None, "desc_score": 0.0, "score": 0.0} for i in range(n)]
    desc = np.zeros((n, m))
    total = np.zeros((n, m))
    for i, il in enumerate(invoice_lines):
        for j, pl in enumerate(po_lines):
            d = description_similarity(il["description"], pl["description"])
            p = _closeness(float(il["unit_price"]), float(pl["unit_price"]))
            q = _closeness(float(il["qty"]), float(pl.get("qty_open", pl.get("qty", 0))))
            desc[i, j] = d
            total[i, j] = w["description"] * d + w["price"] * p + w["quantity"] * q
    rows, cols = linear_sum_assignment(-total)
    assigned = {r: c for r, c in zip(rows, cols)}
    out = []
    for i in range(n):
        j = assigned.get(i)
        if j is not None and desc[i, j] >= threshold:
            out.append({"inv_index": i, "po_index": int(j), "desc_score": float(round(desc[i, j], 4)),
                        "score": float(round(total[i, j], 4))})
        else:
            best = float(round(desc[i].max(), 4))
            out.append({"inv_index": i, "po_index": None, "desc_score": best, "score": 0.0})
    return out
