# Green Route: problem, method and evidence

The goal is to find useful fuel-saving passages by accounting for the moving ocean. This prototype compares a shortest sea route with ocean-aware candidates at the **same cruise speed and departure time**. Every reported fuel difference comes from the same model applied to each actual candidate voyage.

## November 13 implementation update

### Forecast gaps along selected alternatives

The planner now collects the actual start/end positions of uncovered voyage segments on the provisional best route and baseline. It requests forecasts directly at those independent positions, rather than joining disconnected gaps into a new corridor. At most two refinement passes share a 20-second download budget, with at most 120 requested locations per pass. All existing regional, baseline-corridor and earlier refinement samples are retained; the 100 km interpolation limit is not widened to manufacture coverage. The baseline and every retained candidate are then re-evaluated using the same expanded forecast snapshot and original departure/speed.

A distinct alternative can report positive savings only when **both it and the baseline have current, wave and wind inputs for every positive-distance evaluated segment**. Rounded percentages do not establish support. Remaining incomplete alternatives are ineligible; an incomplete baseline cannot support a positive savings claim. Provider outages retain the saved data and truthful limitations, rather than hiding the warning or treating missing conditions as measured calm water. The comparison panel also hides positive percentages in older saved incomplete results until recalculation.

Every new route result also includes an Ocean conditions table for baseline and optimal paths: wave height (m), wave period (s), total ocean-current speed (m/s), signed helpful current push along the route (knots), and wind speed (m/s). Values are distance-weighted over available segment forecasts. Current magnitude is distinct from the component along the ship's heading. Missing values remain unavailable, and older saved results need recalculation for newly introduced fields. Wave period is displayed as forecast context; this change does not add it to the fuel formula or alter route selection. The same fields appear in exported HTML reports.

This corrects the initially reported Mangaluru–Port Blair example: its 8.28% figure was based on an optimal path with only 90.3% coverage and must not be used as a supported saving. Calibration and navigational limitations remain separate from forecast coverage and are not removed by a successful forecast top-up.

The corrected live browser check (departure November 13 at 02:12:59 UTC, 12 kn, 20 t/day) completed two top-up passes requesting 22 uncovered positions. Every evaluated segment on both reported paths then had current, wave and wind inputs. The resulting estimate was **7.65% / 8.113 t fuel** (baseline 106.049 t, selected 97.936 t), with 100% input coverage on each path. The calculation took about 32 seconds in this run. These are uncalibrated offshore-passage estimates; the unresolved Port Blair harbour approach remains excluded. The checked result is recorded in [mangaluru_andaman_forecast_checked.json](mangaluru_andaman_forecast_checked.json). The earlier departure/data combination and incomplete result are retained as history, not used as supported impact.

- The running backend checks forecast age every minute and refreshes the regional marine/wind bundle when its oldest download reaches six hours. Startup refreshes stale caches; failed downloads retain the previous bundle and retry after 15 minutes. This schedule retrieves newer forecasts; it is not a continuous ocean sensor feed. Disable network updates with `ROUTE_FORECAST_AUTO_REFRESH=false`.
- After finding a connected baseline sea path, the engine requests extra model forecasts along it and in parallel corridors 40 km on each side. Target spacing is 35 km, increased on long passages to cap requests at 240 locations. Land locations are excluded. Route-area bundles are reused for six hours; older successful bundles remain explicitly labelled if a refresh fails. Nulls and forecast-horizon expiry remain unknown, never invented observations.
- Both passages and every assessed alternative use one fixed combined forecast snapshot, identified by a content hash. Dense-route missions restrict spatial interpolation to 100 km; regional-only fallback missions retain the disclosed 300 km limit. More queried locations do not increase the provider's native model resolution or certify coastal accuracy.
- The search retains up to four arrival labels per grid node in two-hour buckets, with at most 18,000 expanded labels, a 20-second search budget and four additional destination candidates. Repeated-node waiting loops are prohibited. Single-arrival and departure-snapshot alternatives each have a 15-second search budget. All candidates receive the same detailed voyage-time evaluation, model and cruise speed; the baseline remains eligible and the selected route cannot report greater fuel use than it. These are search budgets, not a promise of total network and request latency.
- Remaining land-clear sea distances, reused coastline checks and bounded forecast-condition caches reduce repeated calculation. Optimistic fuel bounds use the peak downloaded current as a speed limit. Weighted A* priorities (1.15 for single-arrival and 1.35 for multi-arrival generation) focus bounded searches; priority weights never change reported fuel. Search limits, per-phase timings and calculation-limit warnings are exposed in the result; no global optimum is guaranteed.
- The comparison panel now shows actual download age (separate from forecast valid time), route-area sampling availability and the number of distinct assessed passages. Error remains explicitly **unquantified**: no invented accuracy percentage, confidence interval or measured savings is shown.

`GET /api/routes/forecast-status` exposes update status. The single atomic `data/processed/route_forecasts.json` bundle is authoritative for routing; per-dataset files remain available to the data explorer. Public forecast endpoints use Open-Meteo **Best Match**, not explicitly pinned ECMWF/GLORYS models. Open-Meteo's [model update metadata](https://open-meteo.com/en/docs/model-updates) distinguishes provider run time from availability and download time.

Vessel calibration, forecast-error validation, observed shipping-track comparisons and navigational constraints still require appropriate external observations, ship performance records and chart data. These changes do not fabricate those missing inputs. The six-case table below records the earlier November 12 cache and implementation; it is an archived model evaluation, not a benchmark of the new live refreshed pipeline.

Live integration checks on November 13: Mangaluru–Kochi completed through the browser with four assessed passages, equal 12 kn cruise speed, 100% field availability and a valid zero-saving result. Mangaluru–Kolkata completed through the API in about 54 seconds with the bounded search, versus about 138 seconds in the earlier check using the same saved forecasts. The latter estimate was 2.45% / 2.856 t fuel saved, with only 90.3% minimum field coverage and the explicitly excluded ~95.5 km Kolkata harbour/river approach. It reached the multi-arrival calculation limit and remains a partially supported model estimate, not an observed saving or a complete harbour-to-harbour route. Timings vary with network, cache and machine load. Verification: 101 backend tests, 9 frontend request checks, TypeScript check and production build passed.

## Reading the problem definition carefully

| Original point | What the project must demonstrate / defensible wording |
| --- | --- |
| The ocean is moving, with changing currents | Vector currents, including transverse current needed for course keeping, enter the segment speed-over-ground calculation. |
| Waves push against ships | Wave height and relative direction enter the illustrative resistance model. |
| Wind affects voyages | Actual 10 m forecast wind and apparent wind enter an explicit added-resistance calculation. Default windage is illustrative, not calibrated. |
| Static planning can waste fuel | Compare a shortest land-clear route with forecast-aware candidates under identical inputs. Do not claim that all commercial shipping ignores weather; the prototype baseline is an experimental comparator, not an observed conventional voyage. |
| Fuel waste causes CO2 | Compute modelled fuel difference and multiply by the declared HFO factor, 3.114 t CO2/t fuel. No measured voyage reduction is claimed. |
| 90% of international goods move by sea | Use UNCTAD's supported wording: **over 80% by volume**. Definitions and year matter. |
| 95% of India's trade by volume is maritime | Supported by India's Ministry of Ports, Shipping and Waterways. |
| Roughly 300 million tonnes fuel/year | Do not use an undated number without a dataset/year and defined shipping scope. It is not evidence of this project's savings. |
| Nearly 3% of global emissions | Cite IMO's **2.89% of global anthropogenic CO2 in 2018** with that year/scope. Do not silently equate all greenhouse gases and CO2. |
| More than aviation; sixth-largest emitter ahead of Germany | Omitted: rankings/comparisons depend on year, scope and accounting and were not established here. They are unnecessary to demonstrate route-planning capability. |

Primary context sources: [UNCTAD seaborne trade statistics, April 2025](https://unctad.org/news/shipping-data-unctad-releases-new-seaborne-trade-statistics), [India shipping division](https://www.shipmin.gov.in/en/division/shipping), and [Fourth IMO GHG Study 2020](https://www.imo.org/en/ourwork/environment/pages/fourth-imo-greenhouse-gas-study-2020.aspx).

## What changed

1. Marine forecasts are evaluated at cumulative voyage times, not frozen at departure. Final accounting splits graph edges at hourly forecast-selection and forecast-expiry boundaries.
2. Up to four valid nearby locations per field are interpolated within 300 km. Current and wind directions use vector interpolation, avoiding the 359/1-degree averaging error. Nearby null locations do not hide valid neighbouring forecasts. Current directions are towards; waves and wind are from.
3. Wind forecasts now cover the same regional grid as marine data. A public provider refresh on November 12, 2026 returned 126 marine and 126 wind samples, each with 240 hourly slots through November 21 at 23:00 UTC. Null fields and the finite horizon remain explicit.
4. Both routes use identical requested speed through water, reference burn, departure and physical coefficients. There is no slowdown option, optimized-only discount, manufactured minimum saving or weaker invented baseline.
5. Current course keeping rejects impossible progress rather than assigning a fictitious minimum speed. Wave drag remains an illustrative approximation. Wind resistance is derived from apparent-wind drag above the still-air reference, with generic frontal area 800 m2, drag coefficient 0.8, propulsion efficiency 0.65 and SFOC 185 g/kWh; these require vessel calibration. Tailwind does not earn an invented sailing credit.
6. Fuel reconciles as calm-water fuel + current effect + wave effect + wind effect. Forecast coverage is reported per effect on both routes; means exclude unknown portions. A ranking-only allowance of up to 25% of segment fuel discourages missing coverage, but never changes consumed-fuel estimates or savings.
7. Candidates are generated by a bounded time-aware search and a departure-snapshot search on the same coastline-filtered grid. All candidates, including baseline, receive the same fine-grained voyage evaluation. A single arrival label per node limits search completeness: no global optimum is certified.
8. Mission impact selects the latest inserted result even when saves share an identical timestamp, so an older result cannot win a clock-tick tie.

Sources for fields and physical conventions: [Open-Meteo marine API](https://open-meteo.com/en/docs/marine-weather-api), [Open-Meteo wind fields](https://open-meteo.com/en/docs), [IMO MEPC.1/Circ.796](https://wwwcdn.imo.org/localresources/en/OurWork/Environment/Documents/Circ-796.pdf), [ITTC speed/power guidance](https://ittc.info/media/9787/75-04-01-011.pdf). These sources justify model structure; they do not validate the default vessel parameters or this project's predictions.

## Reproducible six-case model evaluation

**Inputs:** departure November 13, 2026, 00:00 UTC (05:30 IST); 12 kn speed through water and 20 t/day reference burn at that speed for both paths. Same data cache and coefficients. Every selected case is retained, including zero savings and limited coverage.

| Passage | Baseline fuel t | Ocean-aware fuel t | Saving | Fuel saved t | Arrival change min | Minimum field coverage |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Mangaluru -> Kochi | 13.593 | 13.593 | 0.00% | 0.000 | +0.0 | 100.0% |
| Mangaluru -> Chennai | 54.246 | 54.188 | 0.11% | 0.058 | -3.9 | 100.0% |
| Mumbai -> Mangaluru | 26.990 | 26.983 | 0.02% | 0.006 | -0.5 | 100.0% |
| Mumbai -> Kolkata | 147.546 | 143.434 | 2.79% | 4.112 | +266.1 | 100.0% |
| Kochi -> Muscat | 94.265 | 94.157 | 0.11% | 0.107 | +3.8 | 87.5% |
| Kochi -> Mumbai | 40.046 | 40.017 | 0.07% | 0.028 | -2.7 | 100.0% |

Mumbai -> Kolkata demonstrates the capability most clearly in these cases: approximately **2.79% / 4.112 t estimated fuel**, equivalent to **12.805 t estimated CO2**, at the same 12 kn. The chosen route is **112.9 nm longer** and arrives **266.1 minutes later**; this time trade-off is part of the result. The rounded displayed fuel totals differ by 4.112 t, whereas savings use unrounded segment sums (4.112 t after rounding).

This is a model estimate for one forecast and uncalibrated vessel profile, **not a measured operational saving, universal minimum percentage, causal experiment, or assurance of forecast accuracy**. The zero-saving short passage is equally valid. The small changes in most cases need uncertainty analysis before operational benefit claims. Coverage means fields exist within the declared radius, not that interpolation resolves coastal jets or local weather.

Full inputs, outputs, per-effect breakdowns, cache hashes and implementation hashes are in [green_route_validation.json](green_route_validation.json). Source refresh metadata are in `.run/route-forecast-refresh.json` and the marine/weather catalog entries. Future refreshed forecasts will change these results; use the recorded cache hashes to identify this evaluation.

## Verification and remaining limits

Automated checks cover physical invariants, same-speed comparisons, a declared synthetic weather/current corridor where a longer route saves fuel, valid zero-saving cases, vector directions, units, nulls, forecast expiry inside one graph edge, expired-value exclusion, component reconciliation, impossible currents, API persistence and reports. Synthetic tests validate mechanisms; they are not real ocean evidence.

This remains a decision-support prototype. The current model needs vessel-specific performance data, calibrated wave/wind response and prediction-error analysis. Generalized coastline avoidance is not validation of depth, draft, harbour approaches, traffic schemes, protected areas, legal constraints or charted hazards. Neither the result nor full forecast coverage certifies navigational safety.

## Running and refreshing

```powershell
.\.venv\Scripts\python.exe scripts/refresh_route_forecasts.py
.\.venv\Scripts\python.exe scripts/evaluate_green_routes.py --planned-at 2026-11-13T00:00:00Z
.\.venv\Scripts\python.exe -m pytest tests -q
```

The refresh fetches genuine public model data and preserves the previous caches if download/validation fails. Refresh again after running archival preprocessing, which otherwise restores historical raw weather. Do not refresh merely to select a more attractive result; record the planning time and retain all evaluation cases.

## Route availability and request handling

Some inland/river ports have water cells isolated by the generalized coastline grid. Normal connected endpoints within 80 km are retained. If that nearest-node passage is disconnected, the engine can choose a pair of genuinely connected offshore nodes within a bounded 150 km of each port. It never draws a connector across land. The response's `port_access` metadata and evidence notes identify the excluded approach; its distance, time, fuel and CO2 are outside both comparison totals. For Mangaluru to Kolkata this can exclude approximately 95.5 km of the Kolkata river/harbour approach, so the result is an offshore sea-passage estimate, not a complete harbour-to-harbour voyage. Unsupported geometry outside this bound still returns a specific explanation.

Long regional searches can exceed the website's former 30-second rewrite cutoff. The local proxy now allows 180 seconds and the browser's route request allows 150 seconds. Identical in-flight retries share one calculation and one saved mission; a different concurrent route receives a clear busy response with a retry interval, rather than starting additional competing CPU work. Completed missions are not silently reused. Validation, unsupported-port, timeout and connection failures have distinct messages.

Frontend request checks: `node --experimental-strip-types --test frontend/lib/api.test.mjs`. Backend tests include shared retries, cancellation, busy responses, connected-offshore fallback, land avoidance and the approach-distance bound.
