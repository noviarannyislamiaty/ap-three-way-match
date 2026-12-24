import pytest

from apmatch.config import DEFAULTS, ConfigError, load_config


def test_default_yaml_loads(cfg):
    assert cfg["price"]["max_pct_over"] == 0.02
    assert cfg["routing"]["queues"]["PRICE_VARIANCE"] == "Procurement Buyer"


def test_overrides_merge_deep(cfg):
    c = load_config(overrides={"price": {"max_pct_over": 0.05}})
    assert c["price"]["max_pct_over"] == 0.05
    assert c["price"]["max_abs_over_line"] == cfg["price"]["max_abs_over_line"]


def test_missing_file_raises(tmp_path):
    with pytest.raises(ConfigError):
        load_config(tmp_path / "nope.yaml")


def test_partial_yaml_falls_back_to_defaults(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("price:\n  max_pct_over: 0.03\n")
    c = load_config(p)
    assert c["price"]["max_pct_over"] == 0.03
    assert c["tax"]["default_rate"] == DEFAULTS["tax"]["default_rate"]


@pytest.mark.parametrize("override", [
    {"price": {"max_pct_over": 1.5}},
    {"fuzzy": {"weights": {"description": 0.5, "price": 0.1, "quantity": 0.1}}},
    {"routing": {"auto_approve_max": 999999, "manager_approve_max": 10}},
    {"roi_assumptions": {"manual_minutes_per_invoice": -1}},
    {"fuzzy": {"min_description_score": 0}},
])
def test_invalid_values_rejected(override):
    with pytest.raises(ConfigError):
        load_config(overrides=override)


def test_non_mapping_yaml_rejected(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("- a\n- b\n")
    with pytest.raises(ConfigError):
        load_config(p)
