"""Load and validate the YAML tolerance / routing configuration."""
from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import yaml

PACKAGE_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = PACKAGE_ROOT / "config" / "tolerances.yaml"

DEFAULTS: dict[str, Any] = {
    "company": "Ferrovia Components Ltd. (fictional)",
    "currency": "USD",
    "price": {"max_pct_over": 0.02, "max_abs_over_line": 50.0, "flag_under_price": False},
    "quantity": {"max_pct_over_receipt": 0.0, "max_units_over_receipt": 0},
    "tax": {"max_abs_diff": 0.50, "default_rate": 0.08},
    "header": {"max_total_diff": 0.05},
    "fuzzy": {
        "min_description_score": 0.55,
        "weights": {"description": 0.70, "price": 0.15, "quantity": 0.15},
    },
    "duplicates": {"window_days": 30, "amount_tolerance": 0.01},
    "routing": {
        "auto_approve_max": 10000.0,
        "manager_approve_max": 50000.0,
        "above_manager": "Finance Controller",
        "manager": "Department Manager",
        "escalate_at_risk_over": 5000.0,
        "reason_priority": [
            "DUPLICATE_INVOICE", "NO_PO", "VENDOR_MISMATCH", "MISSING_RECEIPT",
            "QTY_OVER_RECEIPT", "QTY_OVER_PO", "PRICE_VARIANCE", "UNMATCHED_LINE",
            "TAX_MISMATCH", "TOTAL_MISMATCH",
        ],
        "queues": {},
    },
    "roi_assumptions": {
        "manual_minutes_per_invoice": 12.0,
        "automated_minutes_clean": 1.0,
        "automated_minutes_exception": 8.0,
        "loaded_cost_per_hour": 35.0,
    },
}


class ConfigError(ValueError):
    """Raised when the configuration is invalid."""


def _deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def validate(cfg: dict) -> dict:
    """Check ranges; raise ConfigError with a readable message."""
    p = cfg["price"]
    if not 0 <= float(p["max_pct_over"]) < 1:
        raise ConfigError("price.max_pct_over must be in [0, 1)")
    if float(p["max_abs_over_line"]) < 0:
        raise ConfigError("price.max_abs_over_line must be >= 0")
    if float(cfg["tax"]["max_abs_diff"]) < 0:
        raise ConfigError("tax.max_abs_diff must be >= 0")
    if not 0 <= float(cfg["tax"]["default_rate"]) < 1:
        raise ConfigError("tax.default_rate must be in [0, 1)")
    score = float(cfg["fuzzy"]["min_description_score"])
    if not 0 < score <= 1:
        raise ConfigError("fuzzy.min_description_score must be in (0, 1]")
    w = cfg["fuzzy"]["weights"]
    if abs(sum(float(v) for v in w.values()) - 1.0) > 1e-6:
        raise ConfigError("fuzzy.weights must sum to 1.0")
    r = cfg["routing"]
    if float(r["auto_approve_max"]) > float(r["manager_approve_max"]):
        raise ConfigError("routing.auto_approve_max must be <= routing.manager_approve_max")
    if int(cfg["duplicates"]["window_days"]) < 0:
        raise ConfigError("duplicates.window_days must be >= 0")
    for key, value in cfg["roi_assumptions"].items():
        if float(value) < 0:
            raise ConfigError(f"roi_assumptions.{key} must be >= 0")
    return cfg


def load_config(path: str | Path | None = None, overrides: dict | None = None) -> dict:
    """Load YAML (defaults to config/tolerances.yaml), merge over DEFAULTS, validate."""
    data: dict = {}
    cfg_path = Path(path) if path else DEFAULT_CONFIG_PATH
    if path is not None or cfg_path.exists():
        if not cfg_path.exists():
            raise ConfigError(f"config file not found: {cfg_path}")
        with open(cfg_path, encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}
        if not isinstance(data, dict):
            raise ConfigError("config root must be a mapping")
    cfg = _deep_merge(DEFAULTS, data)
    if overrides:
        cfg = _deep_merge(cfg, overrides)
    return validate(cfg)
