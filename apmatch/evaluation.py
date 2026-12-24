"""Score the engine against the injected ground truth (synthetic data only)."""
from __future__ import annotations

import pandas as pd

from .data_gen import INJECTION_TO_REASON

CLEAN_LABELS = {"clean", "partial_delivery"}


def evaluate(invoices: pd.DataFrame, truth: pd.DataFrame) -> dict:
    m = invoices.merge(truth[["invoice_id", "injected"]], on="invoice_id", how="inner")
    actual = ~m["injected"].isin(CLEAN_LABELS)
    flagged = m["status"] == "EXCEPTION"
    tp = int((actual & flagged).sum())
    fp = int((~actual & flagged).sum())
    fn = int((actual & ~flagged).sum())
    tn = int((~actual & ~flagged).sum())
    per_type = {}
    for label, code in INJECTION_TO_REASON.items():
        sub = m[m["injected"] == label]
        if len(sub) == 0:
            continue
        hit = sub["reason_codes"].fillna("").str.split(";").apply(lambda cs: code in cs)
        primary = (sub["primary_reason"] == code)
        per_type[label] = {"n": int(len(sub)), "expected_code": code,
                           "recall": round(float(hit.mean()), 4),
                           "primary_correct": round(float(primary.mean()), 4)}
    return {
        "invoices_scored": int(len(m)),
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "precision": round(tp / (tp + fp), 4) if tp + fp else 0.0,
        "recall": round(tp / (tp + fn), 4) if tp + fn else 0.0,
        "false_positive_rate": round(fp / (fp + tn), 4) if fp + tn else 0.0,
        "per_type": per_type,
    }
