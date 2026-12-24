# AP 3-way match - demo summary report

* Invoices processed: **178** (value $3,109,229.84)
* Matched: 71, matched within tolerance: 34, exceptions: 73
* Touchless match rate: **59.0%**; auto-approved: 58
* Amount at risk caught: **$473,993.05**; escalated: 15
* Invoice lines matched to PO lines by fuzzy description: 439 / 465 (mean description score 0.967)
* Time saved (estimate from stated assumptions, not measured): 24.12 h (67.7%), $844.08

## Exceptions by primary reason

| Reason | Invoices | $ at risk |
|---|---:|---:|
| PRICE_VARIANCE | 17 | $9,823.90 |
| QTY_OVER_RECEIPT | 12 | $15,986.09 |
| UNMATCHED_LINE | 12 | $2,955.70 |
| MISSING_RECEIPT | 11 | $195,749.90 |
| VENDOR_MISMATCH | 10 | $208,267.71 |
| DUPLICATE_INVOICE | 6 | $40,169.09 |
| TAX_MISMATCH | 5 | $1,040.66 |

## Detection vs injected ground truth (synthetic)

Precision 1.000, recall 1.000, false-positive rate 0.000 (TP 73, FP 0, FN 0, TN 105)

| Injected | n | Expected code | Recall | Primary reason correct |
|---|---:|---|---:|---:|
| price_variance | 17 | PRICE_VARIANCE | 1.00 | 1.00 |
| short_ship | 12 | QTY_OVER_RECEIPT | 1.00 | 1.00 |
| missing_receipt | 11 | MISSING_RECEIPT | 1.00 | 1.00 |
| wrong_vendor | 10 | VENDOR_MISMATCH | 1.00 | 1.00 |
| tax_mismatch | 5 | TAX_MISMATCH | 1.00 | 1.00 |
| unordered_item | 12 | UNMATCHED_LINE | 1.00 | 1.00 |
| duplicate | 6 | DUPLICATE_INVOICE | 1.00 | 1.00 |

## Price tolerance sensitivity

| Tolerance | Price flags | Injected | Clean |
|---:|---:|---:|---:|
| 0% | 69 | 17 | 52 |
| 1% | 17 | 17 | 0 |
| 2% | 17 | 17 | 0 |
| 3% | 17 | 17 | 0 |
| 5% | 17 | 17 | 0 |
| 8% | 17 | 17 | 0 |
| 10% | 17 | 17 | 0 |
| 15% | 17 | 17 | 0 |
