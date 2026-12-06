"""Command-line entry point.

Example::

    python -m xray.cli --year 2026 --gp Monza --session Q --drivers top4
    python -m xray.cli --synthetic          # offline demo with a simulated lap
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402

from xray import DISCLAIMER  # noqa: E402
from xray.config import ConfigError, load_config  # noqa: E402
from xray.constants import limits_for_year  # noqa: E402
from xray.physics import OUTPUT_COLUMNS, LapKPIs  # noqa: E402
from xray.pipeline import (  # noqa: E402
    analyse_laps,
    describe_lap,
    headline,
    headline_driver,
    load_laps,
    load_synthetic_laps,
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
        loaded = load_synthetic_laps(cfg, args.drivers)
        tag = "synthetic"
    else:
        from xray.data import SessionUnavailableError

        try:
            loaded = load_laps(
                args.year,
                args.gp,
                args.session,
                args.drivers,
                source=args.source,
                lap=args.lap,
                fallback_sessions=tuple(s for s in args.fallback.split(",") if s),
                cache_dir=args.cache,
                ti_root=args.ti_root,
                log=lambda m: print(f"!! {m}"),
            )
        except SessionUnavailableError as exc:
            print(
                f"Data unavailable: {exc}\nRe-run with --synthetic for an offline demo.",
                file=sys.stderr,
            )
            return 3
        tag = f"{args.year}_{_slug(args.gp)}"
        print(f"Using data source: {loaded.source}")
    for drv, why in loaded.skipped.items():
        print(f"!! Skipping {drv}: {why}")
    if not loaded.laps:
        print("No lap could be analysed.", file=sys.stderr)
        return 3
    context = loaded.context

    out = Path(args.outdir)
    out.mkdir(parents=True, exist_ok=True)
    analyses = analyse_laps(loaded, cfg, limits, adaptive=args.adaptive, monte_carlo=not args.no_mc)
    results = {d: a.df for d, a in analyses.items()}
    kpis: dict[str, LapKPIs] = {d: a.kpis for d, a in analyses.items()}
    from xray import plots

    for drv, an in analyses.items():
        df = an.df
        df[OUTPUT_COLUMNS + ["p_wheel_kw"]].to_csv(
            out / f"energy_xray_{tag}_{drv}.csv", index=False, float_format="%.4f"
        )
        print(f"{drv}: {describe_lap(df.attrs)}; analysed in {an.elapsed_s:.2f} s")
        cuts = an.cut_points_m
        print(f"     battery cuts at {', '.join(f'{c:.0f} m' for c in cuts) or 'none'}")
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
    for drv, an in analyses.items():
        for w in an.warnings:
            any_warning = True
            print(f"  [{drv}] WARNING {w}")
        for n in an.notes:
            print(f"  [{drv}] note: {n}")
    if not any_warning:
        print("  No regulation inconsistency detected.")
    first = headline_driver(kpis)
    print("\nDraft headline:\n  " + headline(kpis[first], first, context, loaded.synthetic))
    print(f"\nOutputs written to {out.resolve()}\n{DISCLAIMER}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
