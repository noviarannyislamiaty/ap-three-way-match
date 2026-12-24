"""One-command demo: regenerate the seeded data, run the engine, write outputs/."""
from __future__ import annotations

from .data_gen import generate, write
from .pipeline import DEFAULT_DATA_DIR, DEFAULT_OUT_DIR, run_pipeline


def main() -> dict:
    write(generate(n_pos=160, seed=42), DEFAULT_DATA_DIR)
    res = run_pipeline(DEFAULT_DATA_DIR, None, DEFAULT_OUT_DIR)
    s, ev, roi = res["summary"], res["evaluation"], res["summary"]["roi"]
    print(f"Invoices processed      : {s['invoices']} (${s['invoice_value']:,.2f})")
    print(f"Status                  : {s['status_counts']}")
    print(f"Touchless match rate    : {s['match_rate']:.1%}")
    print(f"Exceptions              : {s['exceptions']}  by reason {dict((k, v['count']) for k, v in s['exceptions_by_primary_reason'].items())}")
    print(f"Amount at risk caught   : ${s['amount_at_risk_caught']:,.2f}")
    print(f"Lines fuzzy-matched     : {s['lines_matched_to_po']}/{s['invoice_lines']}")
    if ev:
        print(f"Detection vs truth      : precision {ev['precision']:.3f}, recall {ev['recall']:.3f}")
    print(f"Est. time saved (assum.): {roi['hours_saved']} h, ${roi['cost_saved']:,.2f}")
    print(f"Outputs written to      : {res['out_dir']}")
    return res


if __name__ == "__main__":
    main()
