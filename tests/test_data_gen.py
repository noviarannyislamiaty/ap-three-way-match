import pandas as pd

from apmatch.data_gen import INJECTION_TO_REASON, generate


def test_generation_is_seeded():
    a, b = generate(40, seed=7), generate(40, seed=7)
    for k in a:
        pd.testing.assert_frame_equal(a[k], b[k])


def test_different_seed_differs():
    assert not generate(40, seed=1)["invoice_headers"].equals(generate(40, seed=2)["invoice_headers"])


def test_invoice_totals_are_consistent():
    f = generate(60, seed=3)
    h, l = f["invoice_headers"], f["invoice_lines"]
    net = (l["qty"] * l["unit_price"]).round(2).groupby(l["invoice_id"]).sum()
    merged = h.set_index("invoice_id").join(net.rename("calc"))
    assert ((merged["net_amount"] - merged["calc"]).abs() < 0.02).all()
    assert ((merged["total_amount"] - merged["net_amount"] - merged["tax_amount"]).abs() < 0.02).all()


def test_every_invoice_has_truth_and_known_label():
    f = generate(160, seed=42)
    truth = f["ground_truth"]
    assert set(truth["invoice_id"]) == set(f["invoice_headers"]["invoice_id"])
    assert set(truth["injected"]) <= set(INJECTION_TO_REASON) | {"clean", "partial_delivery"}


def test_bundled_csv_matches_seed_42(tmp_path):
    from pathlib import Path
    bundled = pd.read_csv(Path(__file__).resolve().parent.parent / "data" / "ground_truth.csv")
    assert bundled["injected"].tolist() == generate(160, seed=42)["ground_truth"]["injected"].tolist()
