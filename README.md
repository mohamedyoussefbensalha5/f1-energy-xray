# F1 Energy X-Ray

> *Independent project, not affiliated with Formula 1, the FIA or any team. F1 and related marks
> are trademarks of Formula One Licensing B.V.*

**F1 Energy X-Ray estimates the hidden 2026 Formula 1 hybrid energy strategy from public
telemetry only.** It applies an inverse (backward-facing) longitudinal model to the speed,
throttle and brake traces published through FastF1. From these it reconstructs, point by point,
how much power the MGU-K is probably deploying or harvesting while the driver is at full
throttle. It then classifies every metre of the lap (deploy / ICE only / harvest at full
throttle / braking or part throttle) and reports lap energy KPIs. Every number is an
**estimate with an uncertainty band**: a Monte Carlo over mass, CdA, ICE power and driveline
efficiency.

![Track map of Piastri's 2026 Italian GP qualifying lap, coloured by estimated energy state](outputs/examples/map_2026_monza_PIA.png)

## Quick start

**Analysis notebook** (figures): [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/mohamedyoussefbensalha5/f1-energy-xray/blob/main/notebooks/01_energy_xray.ipynb)  
**Full web application** (FastAPI + React, started inside Colab, ≈3 min): [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/mohamedyoussefbensalha5/f1-energy-xray/blob/main/notebooks/02_web_app.ipynb)

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt && pip install -e .

# Real data (FastF1 first, then the TracingInsights archive; raw files stay git-ignored)
python -m xray.cli --year 2026 --gp Monza --session Q --drivers top4

# Offline demo with simulated laps (always labelled SYNTHETIC)
python -m xray.cli --synthetic

pytest --cov            # tests + coverage
ruff check .            # lint
```

The CLI writes `outputs/energy_xray_<year>_<gp>_<driver>.csv`, a lap X-ray and a track map per
driver, a driver comparison and a tornado chart (PNG, 200 dpi). It prints:

- which data source, session and lap it used, including when a clean-air lap was preferred
  over the fastest lap;
- the KPI table;
- regulation warnings and data-quality notes;
- a draft headline that quotes the uncertainty range.

`--source fastf1|tracinginsights|auto` selects the data source (`auto` tries FastF1 first).
With `--source fastf1`, unavailable sessions fall back along `--fallback` (default
`FP3,FP2,FP1`). Older seasons (`--year 2025` and earlier) use the 2014-2025 limits and
`config/vehicle_2025.yaml`.

CSV columns: `t` [s], `dist` [m], `v` [km/h], `a` [m/s²], `throttle` [%], `brake` [0/1],
`p_elec_kw` (estimate with nominal parameters), `p_lo_kw` / `p_hi_kw` (Monte Carlo P10 / P90),
`state`, `p_wheel_kw`.

### Web application (API + dashboard)

Same architecture as a production decision-support tool: a **FastAPI** backend
(SQLAlchemy 2, Pydantic, SQLite in demo / any SQLAlchemy database via `DATABASE_URL`) and a
**React 19 + Vite + TypeScript + Tailwind + Recharts** frontend.

```
Browser (React SPA) ──HTTP/JSON──▶ FastAPI ──▶ xray pipeline (physics, Monte Carlo, checks)
     pages: Analyses · Analysis X-ray     │            │
     Validation · Assumptions · Method    ▼            ▼
                                     SQLite/PostgreSQL   FastF1 / TracingInsights (data/raw)
```

| Endpoint | Purpose |
|---|---|
| `GET /api/health`, `GET /api/meta` | liveness; regulation limits, assumptions with provenance |
| `POST /api/analyses` | queue an analysis (runs in the background; 202) |
| `GET /api/analyses`, `GET /api/analyses/{id}` | history; status, live progress, KPIs, warnings, notes, headline |
| `GET /api/analyses/{id}/laps/{driver}` | 10 Hz trace (distance, speed, power + band, state, pedals, X/Y) |
| `DELETE /api/analyses/{id}` | delete a run |
| `GET /api/validation` | re-runs the known-truth lap live and grades every criterion |
| `POST /api/sensitivity` | tornado data at an operating point, with optional overrides |

Interactive API documentation (Swagger) is served at `/docs`. If `XRAY_ADMIN_TOKEN` is set,
writes need the `X-Admin-Token` header (operator); everyone else is a read-only visitor.

Run it locally:

```bash
pip install -r requirements.txt && pip install -e .
cd frontend && npm ci && npm run build && cd ..
uvicorn app.asgi:app --app-dir backend --port 8000   # http://localhost:8000 (app) and /docs (API)
```

For frontend development, run `npm run dev` in `frontend/` (Vite proxies `/api` to port 8000).
Deployment: `Dockerfile` (API + built app in one container) with the `render.yaml` blueprint, or
the frontend alone on Vercel (`frontend/vercel.json`, `VITE_API_URL` pointing to the API).
Tests: `pytest` (core + API) and `npm test` in `frontend/` (Vitest + Testing Library).

### Data sources

1. **FastF1** ([theOehrly/Fast-F1](https://github.com/theOehrly/Fast-F1)) downloads the official
   F1 live-timing data. Since FastF1 3.9 the live-timing server may require an F1 account: set
   `F1_USERNAME` / `F1_PASSWORD` in your environment (never commit them).
2. **TracingInsights archive** ([TracingInsights/2026](https://github.com/TracingInsights/2026),
   dataset licence Apache-2.0) holds per-lap telemetry generated from the same live-timing data
   with FastF1. It is the backup source identified in the project's study of existing work.
   `xray.tracinginsights` fetches only the requested session with a sparse Git clone into
   `data/raw/` (git-ignored) and applies the same lap filters. Figures credit the source in
   their footer. Its telemetry is FastF1's merged car + position data (~7 Hz, where position
   samples carry interpolated speed); X/Y are converted from 1/10 m to metres.

## Method

1. **Data** (`xray.data`, `xray.tracinginsights`). Take the fastest *valid* lap per driver.
   Deleted laps, in/out laps, laps without a time, FastF1-generated laps and laps under
   yellow / SC / VSC / red are excluded. A clean-air lap (no car within 1 s ahead) is preferred
   when it is within 0.5 % of the fastest lap, and the CLI says when it does so.
2. **Signal** (`xray.signal`). Drop duplicate timestamps and resample to a uniform 10 Hz grid.
   Continuous channels are interpolated linearly. Brake and gear use nearest-neighbour (or
   zero-order hold), never linear interpolation. Speed is smoothed and differentiated with a
   Savitzky-Golay filter (1.5 s → 15 points, order 2). Its −3 dB cut-off, computed
   numerically, is **0.717 Hz**, below the ~1.8 Hz Nyquist frequency of ~3.7 Hz car data.
   An optional `adaptive` mode uses a 0.7 s window within ±0.5 s of brake edges.
3. **Plausibility check**. FastF1 channels occasionally *freeze*: speed, throttle and brake
   stay stuck for seconds, sometimes until the end of the lap, with the throttle reading an
   out-of-range 104 %. Three rules flag such data:
   - a throttle reading above 100 % flags the whole constant-speed run around it. On 2026 Monza
     and Suzuka qualifying, 96 % of those readings lie inside frozen segments, and 18 of 22
     Suzuka laps contain one;
   - a jump faster than 60 m/s² that ends a frozen run of ≥ 0.5 s is flagged;
   - any jump faster than 100 m/s² is flagged on its own.

   Flagged spans, widened by half the filter window, are excluded and reported. Each lap gets a
   *valid data* share: below 90 % it is reported as **incomplete** (not comparable) and is not
   used for the draft headline. Single jittery sample pairs in genuine heavy braking are not
   flagged (regression test taken from real Monza data).
4. **Inverse model** (`xray.physics`):

   $$P_{wheel} = \left(m\,a + \tfrac12\,\rho\,C_dA\,v^2 + C_{rr}\,m\,g\right) v$$

   $$P_K = \frac{P_{wheel}}{\eta} - P_{ICE}\quad\text{only when throttle} \ge 98\,\%\text{ and brake} = 0\text{, else NaN}$$

   $$P_K \leftarrow \operatorname{clip}(P_K,\,-250,\,+350)\ \text{kW}$$

   The lower bound is the 2026 full-throttle harvest ("super clipping") cap of 250 kW. The Part
   1 prototype used −350 kW; this is the correction planned in the project's feasibility study.
   States: `deploy` (P_K > +30 kW), `ice_only` (|P_K| ≤ 30 kW), `harvest_ft` (P_K < −30 kW),
   `brake_part` (not at full throttle, so P_K is unobservable).
5. **KPIs**. Deployed energy is Σ max(P_K, 0)·dt and full-throttle harvest is Σ max(−P_K, 0)·dt
   (MJ). The KPIs also give the share of lap time per state, and **battery cut points**:
   deploy → ICE-only/harvest transitions above 250 km/h, merged when < 150 m apart.
6. **Uncertainty** (`xray.uncertainty`). A vectorised Monte Carlo (300 draws, seed 0) draws
   uniformly over the ranges below. It gives P10/P50/P90 per point and for deployed energy.
   A one-at-a-time sensitivity at 300 km/h and 2 m/s² feeds the tornado chart.
7. **Checks** (`xray.checks`). Warn when deployed − full-throttle harvest > 4 MJ (ΔSoC). The
   warning is worded as a *possible* inconsistency, because braking harvest is not observed.
   Also warn when full-throttle harvest > 9 MJ, or if any power escapes the bounds (a bug).
   Data-quality notes report flagged telemetry and harvest that sits just before braking.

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
| P_ICE | 400 kW | ±25 kW | 2026 order of magnitude (350–400 kW depending on efficiency) |
| Monte Carlo | n = 300, seed = 0 | uniform, independent | |

Model constants (thresholds, filter settings, plausibility limits) and all regulation numbers
live in `src/xray/constants.py`.

## Results: 2026 Italian Grand Prix qualifying (estimates)

Top 4 by best valid lap, source: TracingInsights archive. All values are estimates from public
data with a generic car model; they are not team data.

| Driver | Lap analysed | Deployed [MJ] | 80 % range [MJ] | FT harvest [MJ] | Deploy / ICE only / FT harvest / not observed [% of lap] |
|---|---|---|---|---|---|
| GAS | 17, 81.786 s (car < 1 s ahead) | 5.73 | 4.16–7.79 | 1.11 | 42 / 14 / 13 / 31 |
| RUS | 16, 81.846 s (car < 1 s ahead) | 6.42 | 4.68–8.56 | 1.26 | 46 / 11 / 13 / 29 |
| ANT | 15, 82.093 s (clean air; fastest lap 10, 81.882 s, had a car ahead) | 4.42 | 3.32–6.34 | 1.87 | 32 / 22 / 19 / 27 |
| PIA | 15, 81.966 s (clean air) | 5.03 | 3.70–7.09 | 1.28 | 33 / 22 / 14 / 31 |

![Driver comparison, 2026 Italian GP qualifying](outputs/examples/comparison_2026_monza.png)

What the run shows:

- **Deployment profile.** All four cars deploy hardest out of the chicanes and Lesmos. Deployment
  then tapers along each straight, with battery cuts before the braking zones (for example near
  690 m, 1450 m and 3450–3760 m). Short full-throttle harvesting follows before each braking
  point. This matches the "clipping" described in public 2026 analyses.
- **Regulation checks.** GAS and RUS trigger the *possible inconsistency* warning: estimated
  deployment minus observed full-throttle harvest is 4.6 and 5.2 MJ, above the 4 MJ SoC
  swing. That is still consistent if ≥ 0.6 / 1.2 MJ was harvested under braking, which the
  data cannot show.
- **Slipstream bias (interpretation).** Those two laps are also the only ones run with a car
  within 1 s ahead, and they reach 341–342 km/h against 331–332 km/h for the clean-air laps.
  A tow lowers the real drag below the model's CdA, so part of the extra speed is attributed
  to the battery. The clean-air laps (ANT, PIA) are the more trustworthy estimates.
- **Data quality.** On GAS's lap the speed, throttle and brake channels are frozen for ~4 s
  (1814–2242 m, the Roggia approach), then speed "drops" 308 → 118 km/h in 0.18 s. The span
  is excluded and reported; GAS's distances after it are offset by ~80 m.
- **Comparison point.** For 2019 qualifying, Bopaiah & Samuel (2020) estimated ≈ 4 MJ of
  deployment. These 2026 estimates (4.4–6.4 MJ) are higher, as expected with 350 kW instead of
  120 kW, but the 80 % ranges are wide. CdA calibration (Phase 2) is what narrows them.

![Lap X-ray, Piastri, 2026 Italian GP qualifying](outputs/examples/xray_2026_monza_PIA.png)

## Validation results

The tests use a forward simulator (`xray.synthetic`, wrapped by `tests/conftest.py`). It
integrates m·dv/dt = (P_ICE + P_K)·η/v − drag − rolling at 100 Hz over a scripted profile:
corner → 2 s ICE only → **12 s at +350 kW** → 6 s ICE only → **3 s at −120 kW** → braking at
3.5 g. It then samples the result like FastF1: ~3.7 Hz with ±25 % timing jitter, speed rounded
to 1 km/h, and one duplicated timestamp. Results from `pytest` (73 tests including 17 API tests, all passing; coverage **88 %** of
`src/xray` excluding `data.py` and `plots.py`, **96 %** of the backend; plus 22 frontend
Vitest tests):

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
| Run time, one lap with 300 MC draws | EX-NF-01 | — | ~0.01 s (real Monza lap: 0.02 s) | < 10 s ✅ |
| Frozen channel / jitter | — | — | frozen span excluded; real T1 braking not flagged | ✅ |
| Lap filters (FastF1 and archive) | EX-DAT-04/05 | — | out/deleted/yellow laps excluded; clean-air preference | ✅ |
| **Known limitation**: harvest before braking | — | 0.36 MJ | **0.48 MJ** (+32 %) | bias pinned and reported ✅ |

These match the results of the Part 1 prototype notebook (350 kW, 4.20 MJ,
0.48 vs 0.36 MJ).

## Limitations

- **Braking harvest is unobservable.** Under braking the friction brakes and the MGU-K share
  the deceleration in an unknown ratio, so P_K is NaN there. Harvest KPIs only cover full
  throttle, and the ΔSoC check is a *plausibility* check, not proof.
- **CdA dominates the uncertainty.** ±15 % CdA moves P_K by about ±53 kW at 300 km/h, twice
  the effect of ±25 kW of ICE power. Slipstream lowers the real CdA further. The deploy/ICE
  split is only as good as the CdA assumption; Phase 2 adds per-circuit calibration.
- **Filter blending at pedal edges.** The 1.5 s Savitzky-Golay window mixes neighbouring
  phases. Full-throttle harvest just before braking is **over-estimated** (0.48 vs 0.36 MJ on
  the synthetic lap). On the real Monza laps 43–60 % of the full-throttle harvest sits in that
  zone; the pipeline reports it rather than "correcting" it. The same blending delays detected
  battery cuts by ~0.5 s.
- **Clipping biases the band at the limits.** When the car really is at +350 kW, noise above
  the limit is clipped, so the P90 sits on the limit and the estimate is slightly low.
- **~4 Hz public data, occasional artifacts.** Car data is ~3.7 Hz with integer km/h speed, and
  channels sometimes freeze. Anything faster than ~0.7 Hz cannot be resolved. Frozen spans are
  excluded, and the lap distance after them may be offset.
- **Generic car, not team data.** One mass/CdA/ICE/η set is used for all cars, so differences
  between drivers mix strategy with car and aero differences. Results describe what can be
  estimated without privileged access; they say nothing about whether a team's choice was right
  or wrong.
- Wind, gradient, tyre state and fuel burn are not modelled. Active aero is represented only by
  the straight-line CdA.

## References

Regulation values (2026 era, defined once in `src/xray/constants.py`): MGU-K 350 kW,
full-throttle harvest ≤ 250 kW, ΔSoC 4 MJ, ≈ 8.5–9 MJ recoverable per lap, minimum mass 768 kg.
2014–2025 era: MGU-K 120 kW, 2 MJ MGU-K → ES per lap, ΔSoC 4 MJ, 800 kg. These are as
summarised in the project's feasibility study, from:

1. FIA – 2026 Formula 1 Power Unit Technical Regulations, fia.com
2. Formula1.com – "2026 Regulations explained: all you need to know about F1's new power units"
3. Honda Global – "2026 Formula 1 Regulations Overview", January 2026
4. Mercedes-AMG F1 – "Facts and stats: power unit regulation changes"
5. ESPN – "2026 F1 rules: what's new" (ΔSoC 4 MJ, 8–9 MJ recovery)
6. The Race – "Super clipping: how it works and why it's controversial", February 2026 (250 kW cap)
7. Red Bull Racing – "Bull's guide to the F1 2026 regulations" (minimum mass 768 kg)
8. SAE 2026-01-0268 – "Predicting the impact of FIA 2026 power unit regulations on the performance of Formula 1 car"
9. Bopaiah K., Samuel S. – "Strategy for optimizing an F1 car's performance based on FIA regulations", SAE 2020-01-0545
10. Dixon G., Steffen T., Stobart R. – "Unified backwards facing and forwards facing simulation of a HEV", SAE 2015-01-1215
11. FastF1 – github.com/theOehrly/Fast-F1; TracingInsights – github.com/TracingInsights/2026 (Apache-2.0)

Project documents (French) in `docs/`: explanatory sheet (*fiche explicative*) and the Part 1
prototype notebook.

## License

Code: MIT, see [LICENSE](LICENSE). Raw FastF1 / TracingInsights data and caches are never
committed (`cache/`, `data/raw/` are git-ignored); only derived results are.

## Disclaimer

Independent project, not affiliated with Formula 1, the FIA or any team. F1 and related marks
are trademarks of Formula One Licensing B.V. All values are model estimates derived from public
data, shown with their uncertainty range.
