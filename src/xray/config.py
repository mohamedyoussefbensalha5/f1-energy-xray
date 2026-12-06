"""Load and validate vehicle/model assumptions from YAML into a frozen dataclass."""

from __future__ import annotations

import os
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import yaml

from xray.constants import FIRST_YEAR_2026_ERA

CONFIG_ENV_VAR = "XRAY_CONFIG_DIR"
"""Environment variable that may point to a directory holding the YAML files."""


class ConfigError(ValueError):
    """Raised when a configuration file is missing, malformed or out of range."""


@dataclass(frozen=True)
class VehicleConfig:
    """Vehicle and Monte Carlo assumptions.

    Attributes
    ----------
    era : str
        Era label the file was written for.
    mass_kg, rho, cda_m2, crr, eta_drive, p_ice_kw : float
        Nominal vehicle parameters (SI units except kW).
    mc_n : int
        Number of Monte Carlo draws.
    seed : int
        Random seed.
    mass_kg_range, cda_rel_range, p_ice_kw_range, eta_range : tuple of float
        (low, high) offsets around nominal. ``cda_rel_range`` is relative
        (fraction of nominal); the others are absolute.
    notes : dict
        ``{key: "source: ..." | "assumption: ..."}`` provenance for every entry.
    """

    era: str
    mass_kg: float
    rho: float
    cda_m2: float
    crr: float
    eta_drive: float
    p_ice_kw: float
    mc_n: int
    seed: int
    mass_kg_range: tuple[float, float]
    cda_rel_range: tuple[float, float]
    p_ice_kw_range: tuple[float, float]
    eta_range: tuple[float, float]
    notes: dict[str, str]

    def with_overrides(self, **kwargs: Any) -> VehicleConfig:
        """Return a copy with some fields replaced (e.g. ``cda_m2=0.9``)."""
        return replace(self, **kwargs)


def _default_config_dirs() -> list[Path]:
    dirs: list[Path] = []
    env = os.environ.get(CONFIG_ENV_VAR)
    if env:
        dirs.append(Path(env))
    dirs.append(Path.cwd() / "config")
    # Repository checkout (src layout): <repo>/src/xray/config.py -> <repo>/config
    dirs.append(Path(__file__).resolve().parents[2] / "config")
    return dirs


def default_config_path(year: int = FIRST_YEAR_2026_ERA) -> Path:
    """Locate the YAML file for a season.

    Parameters
    ----------
    year : int
        Season; selects ``vehicle_2026.yaml`` (>= 2026) or ``vehicle_2025.yaml``.

    Returns
    -------
    Path
        First existing candidate among ``$XRAY_CONFIG_DIR``, ``./config`` and the
        repository ``config/`` directory.

    Raises
    ------
    ConfigError
        If no candidate exists.
    """
    name = "vehicle_2026.yaml" if year >= FIRST_YEAR_2026_ERA else "vehicle_2025.yaml"
    for d in _default_config_dirs():
        if (d / name).is_file():
            return d / name
    raise ConfigError(f"Could not find {name}; set {CONFIG_ENV_VAR} to the config directory.")


def _entry(section: dict[str, Any], key: str, notes: dict[str, str]) -> Any:
    if key not in section:
        raise ConfigError(f"Missing config key '{key}'.")
    item = section[key]
    if not isinstance(item, dict) or "value" not in item:
        raise ConfigError(f"Config key '{key}' must be a mapping with a 'value'.")
    if "source" in item:
        notes[key] = f"source: {item['source']}"
    elif "assumption" in item:
        notes[key] = f"assumption: {item['assumption']}"
    else:
        raise ConfigError(f"Config key '{key}' needs a 'source' or 'assumption' note (EX-DAT-06).")
    return item["value"]


def _range(value: Any, key: str) -> tuple[float, float]:
    if not isinstance(value, list | tuple) or len(value) != 2:
        raise ConfigError(f"'{key}' must be a [low, high] pair.")
    lo, hi = float(value[0]), float(value[1])
    if lo > 0 or hi < 0:
        raise ConfigError(f"'{key}' must bracket zero, got [{lo}, {hi}].")
    return lo, hi


def load_config(path: str | Path | None = None, year: int = FIRST_YEAR_2026_ERA) -> VehicleConfig:
    """Load and validate a vehicle configuration.

    Parameters
    ----------
    path : str or Path, optional
        YAML file. Defaults to :func:`default_config_path` for ``year``.
    year : int
        Season used to pick the default file.

    Returns
    -------
    VehicleConfig
        Frozen, validated configuration.

    Raises
    ------
    ConfigError
        On missing keys, missing provenance notes or physically invalid values.
    """
    p = Path(path) if path is not None else default_config_path(year)
    try:
        raw = yaml.safe_load(p.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ConfigError(f"Cannot read config {p}: {exc}") from exc
    if not isinstance(raw, dict) or "vehicle" not in raw or "monte_carlo" not in raw:
        raise ConfigError(f"{p} must contain 'vehicle' and 'monte_carlo' sections.")

    notes: dict[str, str] = {}
    veh, mc = raw["vehicle"], raw["monte_carlo"]
    vals = {
        k: float(_entry(veh, k, notes))
        for k in ("mass_kg", "rho", "cda_m2", "crr", "eta_drive", "p_ice_kw")
    }
    mc_n = int(_entry(mc, "n", notes))
    seed = int(_entry(mc, "seed", notes))
    dist = _entry(mc, "distribution", notes)
    if dist != "uniform":
        raise ConfigError(f"Only 'uniform' Monte Carlo distribution is supported, got {dist!r}.")
    ranges = {
        k: _range(_entry(mc, k, notes), k)
        for k in ("mass_kg_range", "cda_rel_range", "p_ice_kw_range", "eta_range")
    }

    for k in ("mass_kg", "rho", "cda_m2", "p_ice_kw"):
        if vals[k] <= 0:
            raise ConfigError(f"'{k}' must be positive, got {vals[k]}.")
    if not 0.0 <= vals["crr"] < 0.1:
        raise ConfigError(f"'crr' out of range: {vals['crr']}.")
    if not 0.5 < vals["eta_drive"] <= 1.0:
        raise ConfigError(f"'eta_drive' must be in (0.5, 1], got {vals['eta_drive']}.")
    if vals["eta_drive"] + ranges["eta_range"][1] > 1.0:
        raise ConfigError("eta_drive + eta_range upper bound exceeds 1.")
    if ranges["cda_rel_range"][0] <= -1.0:
        raise ConfigError("cda_rel_range lower bound must be > -1.")
    if mc_n < 1:
        raise ConfigError("monte_carlo.n must be >= 1.")

    return VehicleConfig(
        era=str(raw.get("era", "")), mc_n=mc_n, seed=seed, notes=notes, **vals, **ranges
    )
