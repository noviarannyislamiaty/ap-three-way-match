"""Command-line interface.

  python -m apmatch.cli generate --n-pos 160 --seed 42 --out data
  python -m apmatch.cli match --data data --config config/tolerances.yaml --out outputs
  python -m apmatch.cli explain AP-000123 --data data
"""
from __future__ import annotations

import argparse
import json
import sys

from .config import load_config
from .data_gen import generate, write
from .explain import get_provider
from .matcher import load_frames, run_match
from .pipeline import DEFAULT_DATA_DIR, DEFAULT_OUT_DIR, run_pipeline


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="apmatch", description="AP 3-way match engine")
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate", help="generate seeded synthetic data")
    g.add_argument("--n-pos", type=int, default=160)
    g.add_argument("--seed", type=int, default=42)
    g.add_argument("--out", default=str(DEFAULT_DATA_DIR))
    m = sub.add_parser("match", help="run matching and write the exceptions workbook + report")
    m.add_argument("--data", default=str(DEFAULT_DATA_DIR))
    m.add_argument("--config", default=None)
    m.add_argument("--out", default=str(DEFAULT_OUT_DIR))
    m.add_argument("--explainer", default="template", choices=["template", "anthropic"])
    m.add_argument("--no-sweep", action="store_true")
    e = sub.add_parser("explain", help="print the match result and explanation for one invoice")
    e.add_argument("invoice_id")
    e.add_argument("--data", default=str(DEFAULT_DATA_DIR))
    e.add_argument("--config", default=None)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "generate":
        frames = generate(args.n_pos, args.seed)
        write(frames, args.out)
        print(json.dumps({k: len(v) for k, v in frames.items()}))
        return 0
    if args.cmd == "match":
        res = run_pipeline(args.data, args.config, args.out, get_provider(args.explainer), with_sweep=not args.no_sweep)
        s = res["summary"]
        print(json.dumps({"invoices": s["invoices"], "match_rate": s["match_rate"], "exceptions": s["exceptions"],
                          "amount_at_risk_caught": s["amount_at_risk_caught"], "out_dir": res["out_dir"]}))
        return 0
    if args.cmd == "explain":
        cfg = load_config(args.config)
        inv = run_match(load_frames(args.data), cfg).invoices
        hit = inv[inv["invoice_id"] == args.invoice_id]
        if hit.empty:
            print(f"invoice not found: {args.invoice_id}", file=sys.stderr)
            return 2
        row = hit.iloc[0].to_dict()
        print(json.dumps({k: row[k] for k in ("invoice_id", "status", "reason_codes", "amount_at_risk", "route_to")},
                         default=str))
        print(get_provider("template").explain(row) or "Invoice matched - no exception.")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
