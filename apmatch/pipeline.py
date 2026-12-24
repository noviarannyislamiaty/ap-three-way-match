"""End-to-end pipeline: load -> match -> explain -> evaluate -> report."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from .config import PACKAGE_ROOT, load_config
from .evaluation import evaluate
from .explain import ExplanationProvider, TemplateExplainer
from .matcher import MatchResult, load_frames, run_match
from .report import (chart_exception_breakdown, chart_tolerance_sweep, chart_value_by_status, summarize,
                     write_workbook)

DEFAULT_DATA_DIR = PACKAGE_ROOT / "data"
DEFAULT_OUT_DIR = PACKAGE_ROOT / "outputs"
SWEEP_PCTS = [0.0, 0.01, 0.02, 0.03, 0.05, 0.08, 0.10, 0.15]


def add_explanations(result: MatchResult, provider: ExplanationProvider) -> MatchResult:
    inv = result.invoices.copy()
    inv["explanation"] = [provider.explain(r) for r in inv.to_dict("records")]
    return MatchResult(inv, result.lines)


def tolerance_sweep(frames: dict, cfg: dict, pcts=SWEEP_PCTS) -> pd.DataFrame:
    """Re-run matching at several price tolerances and count PRICE_VARIANCE flags vs injected truth."""
    truth = frames.get("ground_truth")
    rows = []
    for pct in pcts:
        c = {**cfg, "price": {**cfg["price"], "max_pct_over": pct}}
        inv = run_match(frames, c).invoices
        flagged = inv[inv["reason_codes"].str.split(";").apply(lambda cs: "PRICE_VARIANCE" in cs)]
        row = {"max_pct_over": pct, "price_flags": int(len(flagged))}
        if truth is not None:
            lab = flagged.merge(truth[["invoice_id", "injected"]], on="invoice_id", how="left")
            row["true_price_flags"] = int((lab["injected"] == "price_variance").sum())
            row["false_price_flags"] = int((lab["injected"] != "price_variance").sum())
        rows.append(row)
    return pd.DataFrame(rows)


def write_markdown(summary: dict, evaluation: dict | None, sweep: pd.DataFrame | None, path: Path) -> Path:
    s, roi = summary, summary["roi"]
    lines = [
        "# AP 3-way match - demo summary report", "",
        f"* Invoices processed: **{s['invoices']}** (value ${s['invoice_value']:,.2f})",
        f"* Matched: {s['status_counts']['MATCHED']}, matched within tolerance: {s['status_counts']['MATCHED_TOLERANCE']}, "
        f"exceptions: {s['exceptions']}",
        f"* Touchless match rate: **{s['match_rate']:.1%}**; auto-approved: {s['auto_approved']}",
        f"* Amount at risk caught: **${s['amount_at_risk_caught']:,.2f}**; escalated: {s['escalated']}",
        f"* Invoice lines matched to PO lines by fuzzy description: {s['lines_matched_to_po']} / {s['invoice_lines']} "
        f"(mean description score {s['mean_desc_score_matched']:.3f})",
        f"* Time saved (estimate from stated assumptions, not measured): {roi['hours_saved']} h "
        f"({roi['pct_time_saved']:.1%}), ${roi['cost_saved']:,.2f}", "",
        "## Exceptions by primary reason", "", "| Reason | Invoices | $ at risk |", "|---|---:|---:|",
    ]
    for k, v in s["exceptions_by_primary_reason"].items():
        lines.append(f"| {k} | {v['count']} | ${v['at_risk']:,.2f} |")
    if evaluation:
        lines += ["", "## Detection vs injected ground truth (synthetic)", "",
                  f"Precision {evaluation['precision']:.3f}, recall {evaluation['recall']:.3f}, "
                  f"false-positive rate {evaluation['false_positive_rate']:.3f} "
                  f"(TP {evaluation['tp']}, FP {evaluation['fp']}, FN {evaluation['fn']}, TN {evaluation['tn']})", "",
                  "| Injected | n | Expected code | Recall | Primary reason correct |", "|---|---:|---|---:|---:|"]
        for k, v in evaluation["per_type"].items():
            lines.append(f"| {k} | {v['n']} | {v['expected_code']} | {v['recall']:.2f} | {v['primary_correct']:.2f} |")
    if sweep is not None and "true_price_flags" in sweep:
        lines += ["", "## Price tolerance sensitivity", "", "| Tolerance | Price flags | Injected | Clean |", "|---:|---:|---:|---:|"]
        for r in sweep.to_dict("records"):
            lines.append(f"| {r['max_pct_over']:.0%} | {r['price_flags']} | {r['true_price_flags']} | {r['false_price_flags']} |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def run_pipeline(data_dir: str | Path = DEFAULT_DATA_DIR, config_path: str | Path | None = None,
                 out_dir: str | Path = DEFAULT_OUT_DIR, provider: ExplanationProvider | None = None,
                 with_sweep: bool = True) -> dict:
    cfg = load_config(config_path)
    frames = load_frames(data_dir)
    result = add_explanations(run_match(frames, cfg), provider or TemplateExplainer())
    summary = summarize(result.invoices, result.lines, cfg)
    evaluation = evaluate(result.invoices, frames["ground_truth"]) if "ground_truth" in frames else None
    sweep = tolerance_sweep(frames, cfg) if with_sweep else None

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    result.invoices.to_csv(out / "invoice_results.csv", index=False)
    result.lines.to_csv(out / "line_results.csv", index=False)
    write_workbook(result.invoices, result.lines, summary, evaluation, cfg, out / "ap_exceptions.xlsx")
    chart_exception_breakdown(summary, out / "exception_breakdown.png")
    chart_value_by_status(summary, out / "value_by_status.png")
    if sweep is not None and "true_price_flags" in sweep:
        sweep.to_csv(out / "tolerance_sweep.csv", index=False)
        chart_tolerance_sweep(sweep, out / "tolerance_sweep.png", float(cfg["price"]["max_abs_over_line"]))
    write_markdown(summary, evaluation, sweep, out / "summary_report.md")
    payload = {"summary": summary, "evaluation": evaluation,
               "tolerance_sweep": sweep.to_dict("records") if sweep is not None else None}
    (out / "summary.json").write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    return {**payload, "result": result, "out_dir": str(out)}
