# F1 Energy X-Ray

> *Independent project, not affiliated with Formula 1, the FIA or any team. F1 and related marks
> are trademarks of Formula One Licensing B.V.*

**F1 Energy X-Ray estimates the hidden 2026 Formula 1 hybrid energy strategy from public
telemetry only.** It uses FastF1 speed, throttle and brake traces and an inverse
(backward-facing) longitudinal model. From these it reconstructs, point by point, how much
power the MGU-K is probably deploying or harvesting at full throttle. It then classifies every
metre of the lap (deploy / ICE only / harvest at full throttle / braking or part throttle) and
reports lap energy KPIs. Every result is an **estimate with an uncertainty band**: a Monte Carlo
over mass, CdA, ICE power and driveline efficiency.

![Track map coloured by estimated energy state (synthetic example lap)](outputs/examples/map_synthetic_SYA.png)

*The example figures in `outputs/examples/` come from the built-in **synthetic** lap (forward
simulation), not from a real car. See [Status](#status).*

## Quick start

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/<YOUR-GITHUB-USER>/f1-energy-xray/blob/main/notebooks/01_energy_xray.ipynb)
<!-- TODO: replace <YOUR-GITHUB-USER> here and in the notebook's first cell -->

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt && pip install -e .

# Real data (downloads into ./cache, which is git-ignored)
python -m xray.cli --year 2026 --gp Monza --session Q --drivers top4

# Offline demo with simulated laps (always labelled SYNTHETIC)
python -m xray.cli --synthetic

pytest --cov            # tests + coverage
ruff check .            # lint
```

The CLI writes `outputs/energy_xray_<year>_<gp>_<driver>.csv`, the lap X-ray, track map,
driver comparison and tornado PNGs (200 dpi). It prints a KPI table, regulation warnings,
data-quality notes and a draft headline that quotes the uncertainty range. If the requested
session cannot be loaded, it tries `--fallback` sessions (default `FP3,FP2,FP1`) and prints
which one it used. Older seasons (`--year 2025` and earlier) use the 2014-2025 limits and
`config/vehicle_2025.yaml`.

CSV columns: `t` [s], `dist` [m], `v` [km/h], `a` [m/s²], `throttle` [%], `brake` [0/1],
`p_elec_kw` (estimate with nominal parameters), `p_lo_kw` / `p_hi_kw` (Monte Carlo P10 / P90),
`state`, `p_wheel_kw`.

## Method

1. **Data** (`xray.data`). Load the fastest *valid* lap per driver. Deleted laps, in/out laps,
   laps without a time and laps under yellow / SC / VSC / red are excluded. A clean-air lap
   (no car within 1 s ahead) is preferred when it is within 0.5 % of the fastest lap.
2. **Signal** (`xray.signal`). Drop duplicate timestamps and resample to a uniform 10 Hz grid.
   Continuous channels are interpolated linearly. Brake and gear use nearest-neighbour (or
   zero-order hold), never linear interpolation. Speed is smoothed and differentiated with a
   Savitzky-Golay filter (1.5 s → 15 points, order 2). Its −3 dB cut-off, computed
   numerically, is **0.717 Hz**, below the ~1.8 Hz Nyquist frequency of ~3.7 Hz raw data.
   An optional `adaptive` mode uses a 0.7 s window within ±0.5 s of brake edges.
3. **Inverse model** (`xray.physics`):

   $$P_{wheel} = \left(m\,a + \tfrac12\,\rho\,C_dA\,v^2 + C_{rr}\,m\,g\right) v$$

   $$P_K = \frac{P_{wheel}}{\eta} - P_{ICE}\quad\text{only when throttle} \ge 98\,\%\text{ and brake} = 0\text{, else NaN}$$

   $$P_K \leftarrow \operatorname{clip}(P_K,\,-250,\,+350)\ \text{kW}$$

   The lower bound is the 2026 full-throttle harvest ("super clipping") cap of 250 kW, not the
   350 kW deploy limit. States: `deploy` (P_K > +30 kW), `ice_only` (|P_K| ≤ 30 kW),
   `harvest_ft` (P_K < −30 kW), `brake_part` (not at full throttle, so P_K is unobservable).
4. **KPIs**. Deployed energy is Σ max(P_K, 0)·dt and full-throttle harvest is Σ max(−P_K, 0)·dt
   (MJ). The KPIs also give the share of lap time per state, and **battery cut points**:
   deploy → ICE-only/harvest transitions above 250 km/h, merged when < 150 m apart.
5. **Uncertainty** (`xray.uncertainty`). A vectorised Monte Carlo (300 draws, seed 0) draws
   uniformly over the ranges below. It gives P10/P50/P90 per point and for deployed energy.
   A one-at-a-time sensitivity at 300 km/h and 2 m/s² feeds the tornado chart.
6. **Checks** (`xray.checks`). Warn when deployed − full-throttle harvest > 4 MJ (ΔSoC). The
   warning is worded as a *possible* inconsistency, because braking harvest is not observed.
   Also warn when full-throttle harvest > 9 MJ, or if any power escapes the bounds (a bug).

## Assumptions (`config/vehicle_2026.yaml`)

Every value carries a `source` or `assumption` note in the YAML; the loader rejects entries
without one.

| Parameter | Nominal | Monte Carlo range | Note |
|---|---|---|---|
| Mass m | 778 kg | −8 / +12 kg | 768 kg minimum + light qualifying fuel (assumption) |
| Air density ρ | 1.18 kg/m³ | (fixed) | standard conditions |
| CdA | 0.95 m² | ±15 % | straight-line low-drag mode (assumption, calibrated in Phase 2) |
| Crr | 0.012 | (fixed) | assumption, small effect |
| Driveline η | 0.92 | ±0.03 | typical race gearbox efficiency |
| P_ICE | 400 kW | ±25 kW | 2026 order of magnitude |
| Monte Carlo | n = 300, seed = 0 | uniform, independent | |

Model constants (thresholds, filter settings) and all regulation numbers live in
`src/xray/constants.py`.

## Validation results

The tests use a forward simulator (`xray.synthetic`, wrapped by `tests/conftest.py`). It
integrates m·dv/dt = (P_ICE + P_K)·η/v − drag − rolling at 100 Hz over a scripted profile:
corner → 2 s ICE only → **12 s at +350 kW** → 6 s ICE only → **3 s at −120 kW** → braking at
3.5 g. It then samples the result like FastF1: ~3.7 Hz with ±25 % timing jitter, speed rounded
to 1 km/h, and one duplicated timestamp. Results from `pytest` (44 tests, all passing, coverage
**93 %** of `src/xray` excluding `data.py` and `plots.py`):

| Test | Spec | Truth | Estimate | Criterion |
|---|---|---|---|---|
| Deploy phase median P_K | TV-01 | 350 kW | **350.0 kW** | ±5 % ✅ |
| Deployed energy | TV-01 | 4.20 MJ | **4.19 MJ** (MC P10–P90 3.48–4.66, P50 4.22) | ±5 % ✅ |
| ICE-only phase median P_K | TV-01 | 0 kW | **−0.2 kW** | < 10 kW ✅ |
| Harvest phase median P_K | — | −120 kW | **−122 kW** | ±10 % ✅ |
| Bounds under extreme inputs | TV-02 | — | always in [−250, +350] kW | ✅ |
| 5 MJ net deploy lap | TV-03 | — | ΔSoC warning raised | ✅ |
| Monte Carlo reproducibility | TV-04 | — | same seed identical, other seed differs | ✅ |
| SG cut-off | EX-SIG-03 | — | **0.717 Hz** < 1.78 Hz raw Nyquist | 0.6–0.85 Hz ✅ |
| Brake resampling | EX-SIG-05 | — | only 0/1 | ✅ |
| Battery cut point | EX-MOD-05 | 1268 m | **1321 m** (filter lag ≈ 0.5 s) | one cut, < 100 m ✅ |
| Cuts 100 m apart | EX-MOD-05 | — | merged into one | ✅ |
| Sensitivity order | EX-INC-05 | — | CdA ±52.9 > P_ICE ±25.0 > η +16.9/−15.8 > mass −1.5/+2.3 kW | ✅ |
| Run time, one lap with 300 MC draws | EX-NF-01 | — | ~0.01 s | < 10 s ✅ |
| **Known limitation**: harvest before braking | — | 0.36 MJ | **0.48 MJ** (+32 %) | bias pinned and reported ✅ |

![Lap X-ray of the synthetic lap](outputs/examples/xray_synthetic_SYA.png)

## Limitations

- **Braking harvest is unobservable.** Under braking the friction brakes and the MGU-K share
  the deceleration in an unknown ratio, so P_K is NaN there. Harvest KPIs only cover full
  throttle, and the ΔSoC check is a *plausibility* check, not proof.
- **CdA dominates the uncertainty.** ±15 % CdA moves P_K by about ±53 kW at 300 km/h, twice
  the effect of ±25 kW of ICE power. The deploy/ICE split is only as good as the CdA
  assumption. Phase 2 adds per-circuit calibration.
- **Filter blending at pedal edges.** The 1.5 s Savitzky-Golay window mixes neighbouring
  phases. Full-throttle harvest just before braking is **over-estimated** (0.48 vs 0.36 MJ on
  the synthetic lap). The pipeline reports this as a data-quality note with the affected
  energy. It is deliberately not "corrected". The same blending causes a short spurious dip
  right after a corner exit (throttle-on edge), and delays detected battery cuts by ~0.5 s.
- **Clipping biases the band at the limits.** When the car really is at +350 kW, noise above
  the limit is clipped, so the P90 sits on the limit and the estimate is slightly low.
- **~4 Hz public data.** FastF1 car data is ~3.7–4 Hz with integer km/h speed. Anything faster
  than ~0.7 Hz cannot be resolved.
- **Generic car, not team data.** One mass/CdA/ICE/η set is used for all cars. Differences
  between drivers mix strategy with car differences. Results are estimates of a method, not
  measurements, and say nothing about whether a team's choice was right or wrong.
- Wind, gradient, slipstream (partly handled by the clean-air preference), tyre state and
  fuel burn are not modelled.

## Status

Phase 1 (this repository state): core pipeline, tests, CLI, notebook. The validation above
uses synthetic laps. The real 2026 Monza qualifying run has **not** been reproduced yet. In the
development environment the F1 live-timing server answered `401 Unauthorized` for every season.
FastF1 3.10 signs in to an F1 account through the `F1_USERNAME` / `F1_PASSWORD` environment
variables. Set them locally (never commit them, see `.gitignore`) and run the CLI command above.

## Regulation sources

- FIA 2026 Formula 1 Technical Regulations, power unit section: MGU-K 350 kW, 4 MJ maximum
  state-of-charge swing per lap, ~8.5–9 MJ recoverable per lap, 250 kW full-throttle harvest,
  768 kg minimum mass. Values as summarised in table 2 of the project feasibility study
  (`docs/Etude_de_faisabilite_F1_Energy_XRay.pdf`).
- FIA 2025 Formula 1 Technical Regulations, for the 2014–2025 era set: MGU-K 120 kW, 2 MJ
  MGU-K → ES per lap, 4 MJ SoC swing, 800 kg minimum mass.
- Telemetry: [FastF1](https://github.com/theOehrly/Fast-F1) (public live-timing data).

Regulation numbers are defined once, in `src/xray/constants.py`.

## License

MIT, see [LICENSE](LICENSE). Raw FastF1 data and the cache are never committed.

## Disclaimer

Independent project, not affiliated with Formula 1, the FIA or any team. F1 and related marks
are trademarks of Formula One Licensing B.V. All values are model estimates derived from public
data, shown with their uncertainty range.
