import json
from pathlib import Path

import openpyxl
import pytest

from apmatch import cli
from apmatch.data_gen import generate, write
from apmatch.pipeline import run_pipeline
from apmatch.report import roi_estimate

ROOT = Path(__file__).resolve().parent.parent


def test_roi_estimate_arithmetic():
    r = roi_estimate(100, 80, 20, {"manual_minutes_per_invoice": 12, "automated_minutes_clean": 1,
                                   "automated_minutes_exception": 8, "loaded_cost_per_hour": 30})
    # manual 1200 min, automated 80 + 160 = 240 min -> 16 h saved
    assert r["hours_saved"] == 16.0 and r["cost_saved"] == 480.0 and r["pct_time_saved"] == 0.8


def test_roi_zero_invoices():
    r = roi_estimate(0, 0, 0, {"manual_minutes_per_invoice": 12, "automated_minutes_clean": 1,
                               "automated_minutes_exception": 8, "loaded_cost_per_hour": 30})
    assert r["hours_saved"] == 0 and r["pct_time_saved"] == 0.0


@pytest.fixture(scope="module")
def pipeline_run(tmp_path_factory):
    out = tmp_path_factory.mktemp("out")
    return run_pipeline(ROOT / "data", None, out), out


def test_pipeline_writes_all_outputs(pipeline_run):
    _, out = pipeline_run
    for name in ["ap_exceptions.xlsx", "exception_breakdown.png", "value_by_status.png", "tolerance_sweep.png",
                 "summary.json", "summary_report.md", "invoice_results.csv", "line_results.csv"]:
        assert (out / name).exists() and (out / name).stat().st_size > 0, name


def test_workbook_sheets_and_exception_rows(pipeline_run):
    res, out = pipeline_run
    wb = openpyxl.load_workbook(out / "ap_exceptions.xlsx")
    assert {"Summary", "Exceptions", "Routing", "By Reason", "All Invoices", "Line Matches", "Assumptions",
            "Evaluation"} <= set(wb.sheetnames)
    assert wb["Exceptions"].max_row - 1 == res["summary"]["exceptions"]
    assert wb["Exceptions"].freeze_panes == "A2"


def test_bundled_demo_detects_every_injected_exception(pipeline_run):
    res, _ = pipeline_run
    ev = res["evaluation"]
    assert ev["recall"] == 1.0 and ev["precision"] == 1.0
    assert all(v["primary_correct"] == 1.0 for v in ev["per_type"].values())


def test_summary_consistency(pipeline_run):
    res, out = pipeline_run
    s = res["summary"]
    assert sum(s["status_counts"].values()) == s["invoices"]
    assert s["exceptions"] == s["status_counts"]["EXCEPTION"]
    assert abs(sum(v["at_risk"] for v in s["exceptions_by_primary_reason"].values()) - s["amount_at_risk_caught"]) < 0.05
    assert json.loads((out / "summary.json").read_text())["summary"]["invoices"] == s["invoices"]


def test_every_exception_has_explanation_and_queue(pipeline_run):
    res, _ = pipeline_run
    exc = res["result"].exceptions
    assert exc["explanation"].str.len().gt(50).all()
    assert (exc["approval_level"] == "EXCEPTION_REVIEW").all()


def test_tolerance_sweep_zero_tolerance_creates_false_positives(pipeline_run):
    res, _ = pipeline_run
    sweep = {r["max_pct_over"]: r for r in res["tolerance_sweep"]}
    assert sweep[0.0]["false_price_flags"] > 0
    assert sweep[0.02]["false_price_flags"] == 0


def test_cli_generate_and_match(tmp_path, capsys):
    data = tmp_path / "data"
    assert cli.main(["generate", "--n-pos", "30", "--seed", "5", "--out", str(data)]) == 0
    assert cli.main(["match", "--data", str(data), "--out", str(tmp_path / "out"), "--no-sweep"]) == 0
    printed = capsys.readouterr().out.strip().splitlines()[-1]
    assert json.loads(printed)["invoices"] > 0


def test_cli_explain_unknown_invoice(capsys):
    assert cli.main(["explain", "AP-999999", "--data", str(ROOT / "data")]) == 2


def test_cli_explain_known_exception(capsys):
    import pandas as pd
    truth = pd.read_csv(ROOT / "data" / "ground_truth.csv")
    inv_id = truth[truth["injected"] == "price_variance"]["invoice_id"].iloc[0]
    assert cli.main(["explain", inv_id, "--data", str(ROOT / "data")]) == 0
    assert "Procurement Buyer" in capsys.readouterr().out


def test_small_generated_dataset_runs_end_to_end(tmp_path):
    write(generate(25, seed=11), tmp_path / "d")
    res = run_pipeline(tmp_path / "d", None, tmp_path / "o", with_sweep=False)
    assert res["summary"]["invoices"] > 0 and res["tolerance_sweep"] is None
