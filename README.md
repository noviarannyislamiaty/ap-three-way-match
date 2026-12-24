# AP 3-Way Match Engine (PO vs Goods Receipt vs Invoice)

Portfolio project. The client, vendors, items and every number below are **synthetic**; the client
"Ferrovia Components Ltd." and all vendor names are fictional.

## Client problem

A mid-size manufacturer's accounts-payable team keys every supplier invoice by hand and ticks it
against the purchase order (PO) and the warehouse goods receipt (GR). Supplier wording never matches
the PO ("BOLT HEX M8X40 ZN" vs "Hex bolt M8 x 40mm zinc plated"), deliveries arrive in several drops,
and overcharges, short shipments, duplicate re-submissions and invoices from the wrong vendor slip
through. They want:

* automatic 3-way matching with tolerances they can tune without a developer,
* every exception classified with a reason code, a dollar amount at risk and a next step,
* routing to the right queue / approver by amount and exception type,
* an Excel workbook the AP team can work from, plus a short summary for the controller.

## Solution

```
 data/*.csv  (POs, goods receipts, invoice headers + lines, vendors)
      |
      v
 +------------------+   config/tolerances.yaml (price %, $ cap, qty, tax, fuzzy threshold,
 | apmatch.matcher  |<--  duplicate window, routing bands & queues, ROI assumptions)
 |  1 duplicates    |  exact normalised number  |  same vendor+PO+amount within N days
 |  2 header checks |  PO exists, vendor = PO vendor
 |  3 line matching |  fuzzy description + price/qty closeness, Hungarian assignment (scipy)
 |  4 line checks   |  receipt exists, qty <= received-not-yet-invoiced, qty <= open PO,
 |                  |  price within % AND $ tolerance  (partial deliveries tracked cumulatively)
 |  5 tax / totals  |  tax recomputed from PO tax rates, header total = lines + tax
 +------------------+
      |  status (MATCHED / MATCHED_TOLERANCE / EXCEPTION), reason codes, $ at risk
      v
 apmatch.routing  -> auto-approve | dept manager | controller | exception queue (+ escalation)
 apmatch.explain  -> TemplateExplainer (offline, deterministic)  | AnthropicExplainer (optional)
 apmatch.report   -> ap_exceptions.xlsx, summary_report.md, summary.json, PNG charts
 apmatch.api      -> FastAPI  POST /match, GET /health
 apmatch.cli      -> generate | match | explain
```

Reason codes: `DUPLICATE_INVOICE`, `NO_PO`, `VENDOR_MISMATCH`, `MISSING_RECEIPT`, `QTY_OVER_RECEIPT`,
`QTY_OVER_PO`, `PRICE_VARIANCE`, `UNMATCHED_LINE`, `TAX_MISMATCH`, `TOTAL_MISMATCH`. The primary reason
(used for routing) follows `routing.reason_priority` in the YAML.

**Amount at risk** = the overbilled part of a line (price excess x qty, units billed beyond what was
received or ordered, extra unordered lines, excess tax); the whole invoice for duplicates, unknown PO
and vendor mismatch.

## How to run

```bash
python3 -m pip install -r requirements.txt   # all are common libraries
python -m apmatch.demo                        # one command: regenerate seeded data, match, write outputs/
```

Other entry points:

```bash
python -m apmatch.cli generate --n-pos 160 --seed 42 --out data
python -m apmatch.cli match --data data --config config/tolerances.yaml --out outputs
python -m apmatch.cli explain AP-000004 --data data
uvicorn apmatch.api:app --port 8000           # then POST /match (see tests/test_api.py for a payload)
```

Optional LLM explanations: `AP_EXPLAINER=anthropic` (or `--explainer anthropic`) uses the Claude API
through the `anthropic` SDK (`pip install anthropic`, credential via `ant auth login` or
`ANTHROPIC_API_KEY`; model from `AP_LLM_MODEL`, default `claude-opus-5-5`). **This adapter is untested
against the live API in this repo**; only its request/refusal handling is tested with a fake client.
The default template explainer needs no network.

## How to test

```bash
python -m pytest -q
```

114 tests, offline: config validation, fuzzy matcher (every catalogue pair), duplicate rules, each
exception type on hand-built cases, partial deliveries, routing bands, explainers, data generator,
Excel/chart/summary outputs, CLI, FastAPI endpoint and an end-to-end run on the bundled data.

## Measured results (from `python -m apmatch.demo`, seed 42)

Synthetic data: 160 POs from 6 fictional vendors and 30 catalogue items, 178 invoices / 465 invoice
lines, with exceptions injected on purpose (the injection log is `data/ground_truth.csv`, used only for
scoring).

| Metric | Value |
|---|---|
| Invoices processed | 178 ($3,109,229.84) |
| Matched / within tolerance / exceptions | 71 / 34 / 73 |
| Touchless match rate | 59.0% |
| Auto-approved (clean and <= $10,000) | 58 |
| Amount at risk caught | $473,993.05 |
| Exceptions escalated to the controller (> $5,000 at risk) | 15 |
| Invoice lines matched to a PO line by fuzzy description | 439 / 465 (the other 26: 12 unordered surcharge lines + 14 lines on held duplicate invoices, which are not line-matched) |
| Lowest description score among matched lines | 0.827 (threshold 0.55) |
| Detection vs injected truth | precision 1.000, recall 1.000 (TP 73, FP 0, FN 0, TN 105) |
| Duplicates caught | 6 / 6 (4 by normalised number, 2 by same vendor+PO+amount within 30 days) |

Exceptions by primary reason: price variance 17 ($9,823.90 at risk), quantity over receipt 12
($15,986.09), unmatched line 12 ($2,955.70), missing receipt 11 ($195,749.90), vendor mismatch 10
($208,267.71), duplicate 6 ($40,169.09), tax mismatch 5 ($1,040.66).

Price-tolerance sweep (`outputs/tolerance_sweep.png`): at 0% tolerance 52 clean invoices are flagged
for price (rounding drift); from 1% upward none are, while all 17 injected price variances stay flagged
(above ~6% the $50-per-line cap is what keeps catching them).

Time saved, **an estimate computed only from the stated assumptions** in `config/tolerances.yaml`
(12 min manual per invoice; 1 min for an auto-matched one; 8 min for a pre-classified exception;
$35/h): 35.6 h manual vs 11.48 h assisted, 24.12 h (67.7%) saved, $844.08 for this batch.

Outputs: `outputs/ap_exceptions.xlsx` (Summary, Exceptions with explanations, Routing, By Reason,
All Invoices, Line Matches, Assumptions, Evaluation), `outputs/summary_report.md`,
`outputs/summary.json`, `outputs/exception_breakdown.png`, `outputs/value_by_status.png`,
`outputs/tolerance_sweep.png`.

## What is tested / what is not

Tested:
* every rule on small hand-built cases (including boundaries such as the $ cap catching a 1% overcharge,
  tolerance passes, date-ordered processing and a second partial invoice without its receipt),
* the fuzzy matcher on all 30 supplier wordings against same-vendor alternatives,
* the full demo pipeline, workbook structure, charts, CLI and API (FastAPI TestClient).

Not tested / limits:
* The perfect precision/recall is on **synthetic data generated by this repo**, whose wording
  variants the abbreviation dictionary was tuned on. Real supplier invoices (OCR noise, unit-of-measure
  conversions, credit notes, multi-PO invoices, foreign currency) were not available, so real-world
  accuracy is unmeasured.
* The live Anthropic adapter (no API key here); only the offline template mode is exercised.
* Time/cost savings are assumptions, not a time-and-motion study.
* No ERP connector, OCR, authentication or persistence; the API is a stateless batch endpoint.
