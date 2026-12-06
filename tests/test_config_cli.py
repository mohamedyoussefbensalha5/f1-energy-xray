import numpy as np
import pandas as pd
import pytest

from xray import cli
from xray.config import ConfigError, load_config
from xray.physics import OUTPUT_COLUMNS


def test_every_entry_has_provenance(cfg):
    assert set(cfg.notes) >= {"mass_kg", "cda_m2", "p_ice_kw", "eta_drive", "n", "seed"}
    assert all(v.startswith(("source:", "assumption:")) for v in cfg.notes.values())
    assert cfg.mass_kg >= 768 and cfg.mc_n == 300 and cfg.seed == 0


def test_2025_config(cfg):
    c = load_config(year=2025)
    assert c.mass_kg >= 800 and c.p_ice_kw > cfg.p_ice_kw
    assert cfg.with_overrides(cda_m2=0.9).cda_m2 == 0.9


@pytest.mark.parametrize(
    "patch, msg",
    [
        ("  mass_kg:\n    value: 778.0\n", "source"),
        ("  mass_kg:\n    value: -1\n    source: x\n", "positive"),
    ],
)
def test_config_validation(tmp_path, patch, msg):
    base = open("config/vehicle_2026.yaml", encoding="utf-8").read()
    start = base.index("  mass_kg:")
    end = base.index("  rho:")
    bad = tmp_path / "bad.yaml"
    bad.write_text(base[:start] + patch + base[end:], encoding="utf-8")
    with pytest.raises(ConfigError, match=msg):
        load_config(bad)


def test_config_missing_file(tmp_path):
    with pytest.raises(ConfigError):
        load_config(tmp_path / "nope.yaml")


def test_cli_synthetic_end_to_end(tmp_path, capsys):
    assert cli.main(["--synthetic", "--drivers", "top2", "--outdir", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "KPI table" in out and "SYNTHETIC" in out and "80 % range" in out
    df = pd.read_csv(tmp_path / "energy_xray_synthetic_SYA.csv")
    assert list(df.columns) == OUTPUT_COLUMNS + ["p_wheel_kw"]
    assert np.nanmax(df["p_elec_kw"]) <= 350
    for name in (
        "xray_synthetic_SYA.png",
        "map_synthetic_SYA.png",
        "comparison_synthetic.png",
        "tornado_synthetic.png",
    ):
        assert (tmp_path / name).stat().st_size > 10_000


def test_cli_bad_config(tmp_path, capsys):
    assert cli.main(["--synthetic", "--config", str(tmp_path / "x.yaml")]) == 2


def test_headline_skips_incomplete_laps():
    from xray.physics import LapKPIs
    from xray.pipeline import headline_driver

    def k(pct):
        return LapKPIs(1, 0, 0, 0, 0, 0, 0, 80, valid_data_pct=pct)

    assert headline_driver({"ANT": k(68.0), "RUS": k(96.0)}) == "RUS"
    assert headline_driver({"ANT": k(68.0)}) == "ANT"
