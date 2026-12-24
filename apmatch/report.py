"""Summary metrics, Excel exceptions workbook and matplotlib charts."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from openpyxl.styles import Alignment, Font, PatternFill  # noqa: E402
from openpyxl.utils import get_column_letter  # noqa: E402

INK, INK2, GRID = "#191919", "#666666", "#e7e7e7"
SERIES_1, SERIES_2 = "#257de0", "#f47230"
STATUS_COLORS = {"MATCHED": "#0aac23", "MATCHED_TOLERANCE": "#fbb315", "EXCEPTION": "#dc3c3d"}
STATUS_ORDER = ["MATCHED", "MATCHED_TOLERANCE", "EXCEPTION"]


def roi_estimate(n_invoices: int, n_clean: int, n_exceptions: int, assumptions: dict) -> dict:
    """Time-saved estimate computed ONLY from the stated assumptions in the config."""
    manual_min = n_invoices * float(assumptions["manual_minutes_per_invoice"])
    auto_min = (n_clean * float(assumptions["automated_minutes_clean"])
                + n_exceptions * float(assumptions["automated_minutes_exception"]))
    saved_h = (manual_min - auto_min) / 60.0
    return {
        "manual_hours": round(manual_min / 60.0, 2),
        "automated_hours": round(auto_min / 60.0, 2),
        "hours_saved": round(saved_h, 2),
        "pct_time_saved": round(saved_h * 60.0 / manual_min, 4) if manual_min else 0.0,
        "cost_saved": round(saved_h * float(assumptions["loaded_cost_per_hour"]), 2),
        "basis": "estimate from stated assumptions in config/tolerances.yaml, not a measurement",
    }


def summarize(invoices: pd.DataFrame, lines: pd.DataFrame, cfg: dict) -> dict:
    n = int(len(invoices))
    counts = invoices["status"].value_counts().reindex(STATUS_ORDER, fill_value=0)
    values = invoices.groupby("status")["total_amount"].sum().reindex(STATUS_ORDER, fill_value=0.0)
    exc = invoices[invoices["status"] == "EXCEPTION"]
    n_clean = int(counts["MATCHED"] + counts["MATCHED_TOLERANCE"])
    by_reason = (exc.groupby("primary_reason").agg(count=("invoice_id", "size"), at_risk=("amount_at_risk", "sum"))
                 .sort_values(["count", "at_risk"], ascending=False))
    all_codes = exc["reason_codes"].str.split(";").explode().value_counts()
    matched_lines = lines[lines["po_line_no"].notna()]
    return {
        "invoices": n,
        "invoice_value": round(float(invoices["total_amount"].sum()), 2),
        "status_counts": {k: int(v) for k, v in counts.items()},
        "status_values": {k: round(float(v), 2) for k, v in values.items()},
        "match_rate": round(n_clean / n, 4) if n else 0.0,
        "auto_approved": int((invoices["approval_level"] == "AUTO").sum()),
        "exceptions": int(len(exc)),
        "amount_at_risk_caught": round(float(exc["amount_at_risk"].sum()), 2),
        "escalated": int(invoices["escalate"].sum()),
        "exceptions_by_primary_reason": {k: {"count": int(r["count"]), "at_risk": round(float(r["at_risk"]), 2)}
                                         for k, r in by_reason.iterrows()},
        "reason_code_occurrences": {k: int(v) for k, v in all_codes.items()},
        "invoice_lines": int(len(lines)),
        "lines_matched_to_po": int(len(matched_lines)),
        "mean_desc_score_matched": round(float(matched_lines["desc_score"].mean()), 4) if len(matched_lines) else 0.0,
        "routing": invoices.groupby("route_to").agg(count=("invoice_id", "size"), value=("total_amount", "sum"))
                   .round(2).reset_index().to_dict("records"),
        "roi": roi_estimate(n, n_clean, int(len(exc)), cfg["roi_assumptions"]),
    }


# ---------------------------------------------------------------- charts
def _style(ax):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=INK2, labelsize=9)
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def chart_exception_breakdown(summary: dict, path: str | Path) -> Path:
    data = summary["exceptions_by_primary_reason"]
    items = sorted(data.items(), key=lambda kv: kv[1]["count"])
    labels = [k.replace("_", " ").title() for k, _ in items]
    counts = [v["count"] for _, v in items]
    fig, ax = plt.subplots(figsize=(9, 4.8), dpi=130)
    ax.barh(labels, counts, color=SERIES_1, height=0.6)
    top = max(counts) if counts else 1
    for i, (_, v) in enumerate(items):
        ax.text(v["count"] + top * 0.01, i, f"{v['count']}  (${v['at_risk']:,.0f} at risk)",
                va="center", fontsize=9, color=INK)
    ax.set_xlim(0, top * 1.55)
    ax.set_xlabel("Invoices (by primary reason)", color=INK2, fontsize=9)
    ax.set_title(f"Exception breakdown: {summary['exceptions']} of {summary['invoices']} invoices held, "
                 f"${summary['amount_at_risk_caught']:,.0f} at risk", loc="left", color=INK, fontsize=11)
    _style(ax)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return Path(path)


def chart_value_by_status(summary: dict, path: str | Path) -> Path:
    names = {"MATCHED": "Matched", "MATCHED_TOLERANCE": "Matched within tolerance", "EXCEPTION": "Exception (held)"}
    order = list(reversed(STATUS_ORDER))
    vals = [summary["status_values"][s] for s in order]
    fig, ax = plt.subplots(figsize=(9, 3.6), dpi=130)
    ax.barh([names[s] for s in order], vals, color=[STATUS_COLORS[s] for s in order], height=0.55)
    top = max(vals) if vals else 1
    for i, s in enumerate(order):
        ax.text(vals[i] + top * 0.01, i, f"${vals[i]:,.0f}  ({summary['status_counts'][s]} invoices)",
                va="center", fontsize=9, color=INK)
    ax.set_xlim(0, top * 1.45)
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda x, _: f"${x/1000:,.0f}k"))
    ax.set_title(f"Invoice value by match status (total ${summary['invoice_value']:,.0f})",
                 loc="left", color=INK, fontsize=11)
    _style(ax)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return Path(path)


def chart_tolerance_sweep(sweep: pd.DataFrame, path: str | Path, abs_cap: float | None = None) -> Path:
    fig, ax = plt.subplots(figsize=(9, 4), dpi=130)
    x = sweep["max_pct_over"] * 100
    ax.plot(x, sweep["true_price_flags"], color=SERIES_1, linewidth=2, marker="o", markersize=6)
    ax.plot(x, sweep["false_price_flags"], color=SERIES_2, linewidth=2, marker="o", markersize=6)
    ax.text(x.iloc[-1] + 0.3, sweep["true_price_flags"].iloc[-1], "injected price variances flagged",
            color=INK, fontsize=9, va="center")
    ax.text(x.iloc[-1] + 0.3, sweep["false_price_flags"].iloc[-1], "clean invoices flagged",
            color=INK, fontsize=9, va="center")
    ax.set_xlim(x.min() - 0.5, x.max() + 7)
    ax.set_xlabel("Price tolerance (% over PO price)", color=INK2, fontsize=9)
    ax.set_ylabel("Invoices with PRICE_VARIANCE", color=INK2, fontsize=9)
    title = "Price tolerance sensitivity"
    if abs_cap is not None:
        title += f" (line cap ${abs_cap:,.0f} held constant)"
    ax.set_title(title, loc="left", color=INK, fontsize=11)
    _style(ax)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return Path(path)


# ---------------------------------------------------------------- excel
def _format_sheet(ws, money_cols=(), pct_cols=()):
    header_fill = PatternFill("solid", fgColor="1F3A5F")
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = header_fill
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"
    headers = [c.value for c in ws[1]]
    for idx, name in enumerate(headers, start=1):
        letter = get_column_letter(idx)
        width = max([len(str(name))] + [len(str(c.value)) for c in ws[letter][1:200] if c.value is not None])
        ws.column_dimensions[letter].width = min(max(10, width + 2), 70)
        if name in money_cols:
            for c in ws[letter][1:]:
                c.number_format = '"$"#,##0.00'
        if name in pct_cols:
            for c in ws[letter][1:]:
                c.number_format = "0.0%"
    if ws.max_row > 1:
        ws.auto_filter.ref = ws.dimensions


def write_workbook(invoices: pd.DataFrame, lines: pd.DataFrame, summary: dict, evaluation: dict | None,
                   cfg: dict, path: str | Path) -> Path:
    path = Path(path)
    exc = invoices[invoices["status"] == "EXCEPTION"].sort_values("amount_at_risk", ascending=False)
    exc_cols = ["invoice_id", "invoice_number", "vendor_name", "po_number", "invoice_date", "total_amount",
                "amount_at_risk", "primary_reason", "reason_codes", "route_to", "escalate", "details"]
    if "explanation" in exc.columns:
        exc_cols.append("explanation")
    roi = summary["roi"]
    summary_rows = [
        ("Company", cfg["company"]),
        ("Invoices processed", summary["invoices"]),
        ("Invoice value (USD)", summary["invoice_value"]),
        ("Matched", summary["status_counts"]["MATCHED"]),
        ("Matched within tolerance", summary["status_counts"]["MATCHED_TOLERANCE"]),
        ("Exceptions", summary["exceptions"]),
        ("Match rate (touchless)", summary["match_rate"]),
        ("Auto-approved", summary["auto_approved"]),
        ("Amount at risk caught (USD)", summary["amount_at_risk_caught"]),
        ("Escalated to controller", summary["escalated"]),
        ("Invoice lines matched to PO lines", f"{summary['lines_matched_to_po']} / {summary['invoice_lines']}"),
        ("Est. hours saved", roi["hours_saved"]),
        ("Est. cost saved (USD)", roi["cost_saved"]),
        ("ROI basis", roi["basis"]),
    ]
    if evaluation:
        summary_rows += [("Detection precision vs injected truth", evaluation["precision"]),
                         ("Detection recall vs injected truth", evaluation["recall"])]
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        pd.DataFrame(summary_rows, columns=["metric", "value"]).to_excel(xw, sheet_name="Summary", index=False)
        exc[exc_cols].to_excel(xw, sheet_name="Exceptions", index=False)
        pd.DataFrame(summary["routing"]).to_excel(xw, sheet_name="Routing", index=False)
        reason_df = pd.DataFrame([{"primary_reason": k, **v} for k, v in summary["exceptions_by_primary_reason"].items()])
        reason_df.to_excel(xw, sheet_name="By Reason", index=False)
        invoices.drop(columns=["explanation"], errors="ignore").to_excel(xw, sheet_name="All Invoices", index=False)
        lines.to_excel(xw, sheet_name="Line Matches", index=False)
        assumptions = [{"section": s, "key": k, "value": str(v)} for s in ("price", "quantity", "tax", "duplicates", "routing", "roi_assumptions")
                       for k, v in cfg[s].items() if not isinstance(v, (dict, list))]
        pd.DataFrame(assumptions).to_excel(xw, sheet_name="Assumptions", index=False)
        if evaluation:
            ev = pd.DataFrame([{"injected": k, **v} for k, v in evaluation["per_type"].items()])
            ev.to_excel(xw, sheet_name="Evaluation", index=False)
        money = {"total_amount", "amount_at_risk", "value", "at_risk", "line_amount", "line_at_risk",
                 "inv_unit_price", "po_unit_price"}
        for ws in xw.book.worksheets:
            _format_sheet(ws, money_cols=money, pct_cols={"price_var_pct"})
        red = PatternFill("solid", fgColor="FDE2E2")
        ws = xw.book["Exceptions"]
        for row in ws.iter_rows(min_row=2):
            if row[10].value in (True, "True"):
                for c in row:
                    c.fill = red
    return path
