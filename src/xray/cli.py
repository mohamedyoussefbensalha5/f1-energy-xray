"""Command-line entry point.

Example::

    python -m xray.cli --year 2026 --gp Monza --session Q --drivers top4
    python -m xray.cli --synthetic          # offline demo with a simulated lap
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from xray import DISCLAIMER  # noqa: E402
from xray.checks import check_regulation, data_quality_notes  # noqa: E402
from xray.config import ConfigError, load_config  # noqa: E402
from xray.constants import limits_for_year  # noqa: E402
from xray.physics import (  # noqa: E402
    OUTPUT_COLUMNS,
    LapKPIs,
    battery_cut_points,
    compute_energy_xray,
    energy_summary,
)
from xray.uncertainty import sensitivity  # noqa: E402


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(text).lower()).strip("_")


def build_parser() -> argparse.ArgumentParser:
    """Create the argument parser."""
    p = argparse.ArgumentParser(
        prog="xray",
        description="F1 Energy X-Ray: estimate MGU-K "
        "deployment and harvesting from public telemetry.",
        epilog=DISCLAIMER,
    )
    p.add_argument("--year", type=int, default=2026)
    p.add_argument("--gp", default="Monza", help="Grand Prix name or round number.")
    p.add_argument("--session", default="Q", help="Session: Q, R, SQ, FP1...")
    p.add_argument(
        "--drivers",
        default="top4",
        help="'topN' (by best valid lap) or comma-separated abbreviations.",
    )
    p.add_argument("--lap", default="fastest", help="'fastest' or a lap number.")
    p.add_argument(
        "--fallback",
        default="FP3,FP2,FP1",
        help="Comma-separated sessions to try if the main one fails ('' = none).",
    )
    p.add_argument("--outdir", default="outputs")
    p.add_argument("--cache", default="cache", help="FastF1 cache directory (git-ignored).")
    p.add_argument("--config", default=None, help="Vehicle YAML (default by year).")
    p.add_argument("--no-mc", action="store_true", help="Skip the Monte Carlo.")
    p.add_argument(
        "--adaptive",
        action="store_true",
        help="Shorter filter window near brake edges (EX-SIG-04).",
    )
    p.add_argument(
        "--source",
        choices=["auto", "fastf1", "tracinginsights"],
        default="auto",
        help="Telemetry source. 'auto' tries FastF1, then the TracingInsights archive.",
    )
    p.add_argument(
        "--ti-root",
        default="data/raw/tracinginsights",
        help="Local clone root for TracingInsights data (git-ignored).",
    )
    p.add_argument(
        "--synthetic",
        action="store_true",
        help="Use simulated laps (offline demo / when FastF1 data is unavailable).",
    )
    return p


def _pick_drivers(spec: str, ranked: list[str]) -> list[str]:
    m = re.fullmatch(r"top(\d+)", spec.lower())
    if m:
        return ranked[: int(m.group(1))]
    return [d.strip().upper() for d in spec.split(",") if d.strip()]


def _load_fastf1_laps(
    args: argparse.Namespace, use_fallback: bool = True
) -> tuple[dict[str, pd.DataFrame], str]:
    from xray.data import get_lap_telemetry, load_session_with_fallback, rank_drivers

    sessions = [args.session]
    if use_fallback:
        sessions += [s for s in args.fallback.split(",") if s and s != args.session]
    ses, used = load_session_with_fallback(args.year, args.gp, sessions, args.cache)
    if used != args.session:
        print(f"!! Session {args.session} unavailable; using fallback session {used}.")
    lap = args.lap if args.lap == "fastest" else int(args.lap)
    laps = {}
    for d in _pick_drivers(args.drivers, rank_drivers(ses)):
        try:
            laps[d] = get_lap_telemetry(ses, d, lap)
        except Exception as exc:  # keep going with the other drivers
            print(f"!! Skipping {d}: {exc}")
    return laps, f"{args.year} {args.gp} {used} (FastF1)"


def _load_ti_laps(args: argparse.Namespace) -> tuple[dict[str, pd.DataFrame], str]:
    from xray import tracinginsights as ti

    event = ti.resolve_event_name(args.year, args.gp)
    ses = ti.load_ti_session(args.year, event, args.session, root=args.ti_root)
    lap = args.lap if args.lap == "fastest" else int(args.lap)
    laps = {}
    for d in _pick_drivers(args.drivers, ti.rank_drivers(ses)):
        try:
            laps[d] = ti.get_lap_telemetry(ses, d, lap)
        except Exception as exc:
            print(f"!! Skipping {d}: {exc}")
    return laps, f"{ses.label} (TracingInsights archive)"


def _load_real_laps(args: argparse.Namespace) -> tuple[dict[str, pd.DataFrame], str]:
    from xray.data import SessionUnavailableError

    if args.source == "fastf1":
        laps, used = _load_fastf1_laps(args)
    elif args.source == "tracinginsights":
        laps, used = _load_ti_laps(args)
    else:
        try:
            laps, used = _load_fastf1_laps(args, use_fallback=False)
        except SessionUnavailableError as exc:
            print(
                f"!! FastF1 download failed ({str(exc).splitlines()[0]}); "
                "trying the TracingInsights archive."
            )
            laps, used = _load_ti_laps(args)
    print(f"Using data source: {used}")
    return laps, used


def _load_synthetic_laps(args: argparse.Namespace, cfg) -> tuple[dict[str, pd.DataFrame], str]:
    from xray.synthetic import SYNTHETIC_DRIVERS, default_profile, simulate_lap

    m = re.fullmatch(r"top(\d+)", args.drivers.lower())
    names = list(SYNTHETIC_DRIVERS)[: int(m.group(1)) if m else len(SYNTHETIC_DRIVERS)]
    laps = {
        n: simulate_lap(cfg, default_profile(**SYNTHETIC_DRIVERS[n]), seed=i, driver=n).raw
        for i, n in enumerate(names)
    }
    return laps, "synthetic"


def describe_lap(attrs: dict) -> str:
    """One-line description of which lap was analysed and why."""
    if attrs.get("synthetic"):
        return "synthetic lap"
    text = f"lap {attrs.get('lap_number')} ({attrs.get('lap_time_s', float('nan')):.3f} s"
    text += ", clean air)" if attrs.get("clean_air") else ", car within 1 s ahead)"
    fl = attrs.get("fastest_lap_number")
    if fl is not None and fl != attrs.get("lap_number"):
        text += (
            f", chosen for clean air instead of fastest lap {fl} "
            f"({attrs.get('fastest_lap_time_s', float('nan')):.3f} s)"
        )
    return text


def headline(kpi: LapKPIs, driver: str, context: str, synthetic: bool) -> str:
    """Draft a social-media headline that states the estimate with its range."""
    rng = (
        f" (80 % range {kpi.deployed_p10_mj:.1f}-{kpi.deployed_p90_mj:.1f} MJ)"
        if kpi.deployed_p10_mj == kpi.deployed_p10_mj
        else ""
    )
    source = "simulated telemetry" if synthetic else "public telemetry"
    text = (
        f"{context}: from {source} and physics, I estimate {driver}'s lap used "
        f"about {kpi.deployed_mj:.1f} MJ of MGU-K deployment{rng}, with "
        f"{kpi.pct_deploy:.0f} % of the lap on electric boost. Independent estimate, "
        "not team data."
    )
    return ("[SYNTHETIC DEMO, not real data] " + text) if synthetic else text


def main(argv: list[str] | None = None) -> int:
    """Run the CLI. Returns a process exit code."""
    args = build_parser().parse_args(argv)
    try:
        cfg = load_config(args.config, year=args.year)
    except ConfigError as exc:
        print(f"Config error: {exc}", file=sys.stderr)
        return 2
    limits = limits_for_year(args.year)

    if args.synthetic:
        laps, used = _load_synthetic_laps(args, cfg)
        context = "Synthetic demo lap"
        tag = "synthetic"
    else:
        from xray.data import SessionUnavailableError

        try:
            laps, used = _load_real_laps(args)
        except SessionUnavailableError as exc:
            print(
                f"Data unavailable: {exc}\nRe-run with --synthetic for an offline demo.",
                file=sys.stderr,
            )
            return 3
        context = used.split(" (")[0]
        tag = f"{args.year}_{_slug(args.gp)}"
    if not laps:
        print("No lap could be analysed.", file=sys.stderr)
        return 3

    out = Path(args.outdir)
    out.mkdir(parents=True, exist_ok=True)
    results: dict[str, pd.DataFrame] = {}
    kpis: dict[str, LapKPIs] = {}
    for drv, raw in laps.items():
        t0 = time.perf_counter()
        df = compute_energy_xray(
            raw, cfg, limits, adaptive=args.adaptive, monte_carlo=not args.no_mc
        )
        elapsed = time.perf_counter() - t0
        results[drv], kpis[drv] = df, energy_summary(df)
        df[OUTPUT_COLUMNS + ["p_wheel_kw"]].to_csv(
            out / f"energy_xray_{tag}_{drv}.csv", index=False, float_format="%.4f"
        )
        cuts = battery_cut_points(df)
        print(f"{drv}: {describe_lap(df.attrs)}; analysed in {elapsed:.2f} s")
        print(f"     battery cuts at {', '.join(f'{c:.0f} m' for c in cuts) or 'none'}")
        from xray import plots

        plots.plot_lap_xray(
            df, f"Energy X-Ray, {context}, {drv} (estimate)", out / f"xray_{tag}_{drv}.png"
        )
        if {"x", "y"} <= set(df.columns):
            plots.plot_track_map(
                df, f"Estimated energy state, {context}, {drv}", out / f"map_{tag}_{drv}.png"
            )
        plt.close("all")

    from xray import plots

    plots.plot_driver_comparison(
        results, kpis, f"MGU-K estimate comparison, {context}", out / f"comparison_{tag}.png"
    )
    plots.plot_tornado(sensitivity(cfg), path=out / f"tornado_{tag}.png")
    plt.close("all")

    print("\nKPI table (estimates):")
    print(plots.kpi_table(kpis).to_string(index=False))
    print("\nRegulation checks:")
    any_warning = False
    for drv, df in results.items():
        for w in check_regulation(df, limits):
            any_warning = True
            print(f"  [{drv}] WARNING {w}")
        for n in data_quality_notes(df):
            print(f"  [{drv}] note: {n}")
    if not any_warning:
        print("  No regulation inconsistency detected.")
    first = next(iter(kpis))
    print("\nDraft headline:\n  " + headline(kpis[first], first, context, args.synthetic))
    print(f"\nOutputs written to {out.resolve()}\n{DISCLAIMER}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
