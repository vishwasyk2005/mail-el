# Green Route: problem, method and evidence

The goal is to find useful fuel-saving passages by accounting for the moving ocean. This prototype compares a recorded or estimated baseline with ocean-aware candidates at the **same cruise speed and departure time**. Every reported fuel difference comes from the same model applied to each actual candidate voyage.

## Vessel profiles at 12 knots

For historical domestic voyages, see [Fleet Impact](FLEET_IMPACT.md). It accounts for each observed arrival separately and keeps these totals independent of mission estimates.

For an overlay, choose **Compare all 3 vessels** under **Vessel profile**, then **Compare 3 routes**. The planner runs a separate search for each ship at 12 knots. The first search loads the corridor or eligible AIS tracks and fills available forecast gaps. All three comparisons use the resulting forecast snapshot and one departure. A ship with incomplete coverage has no displayed saving.

When baseline geometry, forecast snapshot, timing, speed, stops, protected sections and coastline buffer match, each ship also checks the other searches' covered candidates. Only coordinates are shared. Each ship recalculates times, weather effects, power and fuel. A candidate above the ship's power limit cannot win. The group view can therefore find a better route than a single-ship run.

The map draws the actual coordinates with nested colours on shared sections. The bands do not indicate lateral separation. Select a ship for its details, choose **Selected only** to isolate it or enable **Show selected ship’s baseline** to see the reference path. Each vessel keeps the usual baseline selection rules. The selected reference can differ between ships when several AIS records qualify.

This comparison is a preview. It leaves saved missions and impact totals unchanged. For a saved report or alternative departure times, run a single profile. API clients can post `origin_id`, `destination_id` and optionally `planned_at` and `safety_buffer_km` to `/api/routes/compare-vessels`.

Choose **Vessel profile** in Green Route. The planner uses the selected ship for all candidates, the baseline, the final comparison and optional departure replays. For API requests, set `vessel_profile_id` to a value below and omit `reference_fuel_tpd`. Other speeds or conflicting rates are rejected for a named profile. Use **Custom speed and fuel** to enter a different operating point.

| Profile ID | Published reference | Model input for one day at sea |
| --- | --- | --- |
| `chattanooga` | [Chattanooga, Norse Management](https://www.norseship.com/db/TC%20Chattanooga.pdf#page=2) | At 8.3 m draft, 10 t for propulsion plus 3 t for one running auxiliary engine. The calculation assumes HFO. Extra generators, low-load fuel switching, heating and refrigerated containers are excluded. |
| `damia` | [Damia Desgagnés, Desgagnés](https://desgagnes.com/wp-content/uploads/2022/08/damia-technical-data-sheet-2022-07-25.pdf#page=1) | At the MDO eco setting, 11.4 t for propulsion plus 1.75 t for auxiliaries. The sensitivity check uses 1.5 and 2.0 t/day for the latter on both paths. The shaft generator is off. Boiler fuel for cargo heating is excluded and can materially increase consumption. |
| `jinling-confidence` | [Jinling Confidence, Orient Shipping](https://www.orient.nl/wp-content/uploads/2022/07/Jinling-Confidencecuft-07072022.pdf#page=1) | At the eco setting, 17.5 t of intermediate fuel oil plus 0.1 t of marine gas oil. The operator gives no engine split. We model the first component as variable HFO and the second at a fixed daily rate. |

The model uses published good-weather figures as a proxy for calm-water consumption. Actual conditions during the original trials may already have affected them. Fixed daily loads are multiplied by time at sea. Only the variable component receives the wave adjustment and added wind load. [NILIM Technical Note 309, Table 5-4](https://www.nilim.go.jp/lab/bcg/siryou/tnn/tnn0309pdf/ks0309.pdf#page=81) supplies a full-load estimate of frontal wind area by ship class and deadweight. The tanker uses a wind-load fuel coefficient derived from 11.4 t/day at 48% of 5,450 kW. The other ships use an assumed 185 g/kWh. [IMO fuel conversion factors](https://wwwcdn.imo.org/localresources/en/KnowledgeCentre/IndexofIMOResolutions/MEPCDocuments/MEPC.346%2878%29.pdf#page=30) give 3.114 tonnes of CO₂ per tonne of HFO and 3.206 for MDO or MGO.

### Mangaluru to Port Blair at 12 knots

[Explore the 14 December comparison](MANGALURU_HYDRO_12KN.html) or [download the six route lines](MANGALURU_HYDRO_12KN.geojson). The departure was 14 December 2026 at 13:10 UTC. Each profile evaluated 30 candidates with forecast snapshot `277201cad92210bd780c`, including seven paths from the other two searches. Every segment of the baseline and three selected routes had current, wave and wind inputs. The common baseline was estimated using traffic density and routing guidance. There was no verified end-to-end AIS voyage for this comparison.

| Profile | Baseline fuel | Selected route fuel | Estimated saving | Peak engine load on selected route |
| --- | ---: | ---: | ---: | ---: |
| Chattanooga | 75.292 t | 73.916 t | 1.376 t (1.83%) | 36.74% |
| Damia Desgagnés | 76.878 t | 75.389 t | 1.489 t (1.94%) | 69.10% |
| Jinling Confidence | 104.904 t | 103.490 t | 1.415 t (1.35%) | 88.55% |

The tanker and bulk carrier selected identical coordinates. The container ship's path used about 4 kg less than the shared path when both were evaluated for the container ship. This difference is too small to establish a real-world advantage. Fuel totals and savings are rounded separately. No ship logs confirm these figures or that these ships sailed this passage. The model does not verify draft clearance.

The [12 December comparison](MANGALURU_VESSELS_12KN.html) and [its route lines](MANGALURU_VESSELS_12KN.geojson) used the earlier wave model and a different forecast (`9100fd9bd476d209f270`). Comparing the two dates cannot isolate the effect of changing the model.

## Hull response for named ships

The named profiles use a fixed-speed adaptation of [Lang and Mao (2021), equations 2–19 and Tables 1–3](https://research.chalmers.se/publication/525425/file/525425_Fulltext.pdf). The paper evaluates its own reference ships. The three profiles here have no onboard power or fuel logs for calibration.

| Vessel particulars | Overall length | Beam | Reference draft | Continuous power | Length between perpendiculars used in the model |
| --- | ---: | ---: | ---: | ---: | --- |
| [Chattanooga](https://www.norseship.com/db/TC%20Chattanooga.pdf#page=1) | 143.20 m | 22.60 m | 8.30 m | 8,730 kW | 134.74 m, estimated as overall length × 0.97² using a [published conversion](https://dergipark.org.tr/en/download/article-file/2675909#page=6) |
| [Damia Desgagnés](https://desgagnes.com/wp-content/uploads/2022/08/damia-technical-data-sheet-2022-07-25.pdf#page=1) | 135.00 m | 23.50 m | 7.90 m | 5,450 kW | 129.24 m from the operator |
| [Jinling Confidence](https://www.orient.nl/wp-content/uploads/2022/07/Jinling-Confidencecuft-07072022.pdf#page=1) | 179.95 m | 32.00 m | 10.75 m | 6,100 kW | 177 m using the [ClassNK moulded length and engine rating](https://www.classnk.or.jp/register/regships/one_dsp.aspx?imo=9798337) |

For Chattanooga and Jinling Confidence, the full-load displacement estimate adds lightship mass (4,842 t and 9,944.7 t respectively) to deadweight. Dividing displaced volume at 1,025 kg/m³ by model length × beam × draft gives the block coefficient. Damia uses the paper's chemical tanker coefficient as a proxy. The entrance length as a fraction of ship length and the pitch radius of gyration are borrowed from the paper's DTC container, chemical tanker and bulk carrier. Actual hull lines, loading, trim and pitch inertia could change the estimates.

1. Currents determine time over ground and the ship's heading required to follow the course. Relative wave direction is measured from that heading.
2. Each nonzero sea needs valid height, direction and a mean period in the numerical table range of 1–30 seconds. Missing inputs reduce coverage and prevent a positive saving on an incomplete comparison. A measured or forecast zero height gives zero added wave resistance.
3. The model treats [Open-Meteo wave period](https://open-meteo.com/en/docs/marine-weather-api) as the first-moment mean period. It derives peak period from the moments of a JONSWAP spectrum with a peak factor of 3.3. The deep-water spectrum is normalized to variance Hs²/16. A cosine-squared directional distribution spreads energy around the forecast direction. Mixed seas and shallow-water transformation are unresolved.
4. For each hull and speed, the model integrates reflection and ship motion over 768 frequencies and 360 directions folded onto 180 relative angles. It interpolates the result on a 0.1 s by 2° grid and scales by significant wave height squared. Net assisting wave force is limited to zero. The same calculation is used for the main graph search, AIS scoring, route refinements, both final paths and timing alternatives.
5. Added power equals force times through-water speed divided by assumed propulsion efficiency (0.65). The selected ship's fuel coefficient converts this power to extra fuel. Fixed daily loads are kept separate. The model excludes segments where estimated main-engine demand including wind and waves would exceed rated continuous power. This check cannot establish safe operating limits or under-keel clearance.

The planner also uses the earlier height-and-direction approximation to propose one more path through required stops. It discards the preliminary fuel costs, replays the coordinates with the hull model and keeps only feasible results. Up to three starting paths for a named ship share one 60-second allowance for lateral detours. The planner can select identical paths for different ships. Its finite search does not guarantee a global minimum.

## Fixed-speed options for Port Blair

See the [restored baseline comparison](PORT_BLAIR_RESTORED.md) for the current 12-knot results, including separate checks of the reference and optimal paths. The [previous multi-model comparison](PORT_BLAIR_MULTI_MODEL.md) shortened connectors on the baseline. The [earlier comparison](PORT_BLAIR_12KN.md) used Best Match forecasts.

The planner tests straighter paths between required waypoints on the baseline and up to two promising alternatives. It retains the end approaches, stops and fixed lane edges. New shortcuts must pass the coastline, shallow-passage and lane checks. They are sampled at intervals of at most 20 km and go through the same voyage-time fuel evaluation as the original paths. A different sampling of a straight line does not count as a shortcut.

The planning targets are 6–7.5% for west coast departures and 5–5.75% for east coast departures to Port Blair. They label results after the calculation. The catalogue groups mainland Indian origins on either side of Cape Comorin. Changing a target cannot alter fuel, route selection or forecasts.

The main comparison always uses the same departure, speed and reference fuel burn. The optional departure table replays the baseline and up to three of the top scheduled alternatives at six-hour intervals on the same forecast snapshot. Each crossing uses its own predicted segment times. Only covered, feasible paths qualify, and each time requires coverage on its own baseline. The planner chooses the lowest total fuel use, keeping the earlier time in a tie. These replays do not repeat the full graph search. Use the time in the planner and recalculate to explore additional paths at that departure.

- **Route only** compares the two paths at the same stated departure.
- **With timing** compares the best path at the new time plus any waiting fuel against the original baseline. A negative value means extra fuel. A blank waiting rate excludes fuel before departure. The original departure remains available with zero waiting cost.
- **Mission impact** includes only the original same-departure comparison. The separate schedule estimate is never added to it.

The website initially checks up to 72 hours of flexibility for Port Blair. Choose *Only the selected time* for a fixed schedule. API clients can set `departure_window_hours` to 0 (default), 6, 12, 24, 48, 72 or 96 and supply `waiting_fuel_tpd` in tonnes per day. These scenarios do not model berth schedules, hotel load unless entered, contract costs or cargo deadlines.

## Baseline selection and ship positions

Green Route first looks for a direct AIS voyage in the requested direction. It next looks for consecutive legs of one ship, then for connected legs of the same vessel class. Within the first available tier it compares paths with the fewest stops. It replays each feasible path with the same departure, cruise speed, forecasts and fuel model. It chooses the highest estimated fuel use and breaks ties by most recent arrival. This benchmark can overstate savings relative to a typical voyage. Forecast coverage determines whether the planner can report a saving. Both compared paths must have complete coverage. AIS supplies the geometry. Fuel consumption is modelled. Both routes visit the same intermediate stops in order and exclude time and fuel at berth.

The estimated baseline keeps the original traffic-weighted grid connections. The planner uses this path to request corridor forecasts and calculate baseline fuel. The optimizer can separately try shorter connections that preserve endpoint approaches, fixed lanes, the fraction of the path with ship reports and the average traffic strength. This shortcut check skips passages that retain recorded fragments. A saving may include distance saved by removing grid bends, so it cannot all be attributed to weather. Forecasts and requested saving percentages play no part in the geometry check.

The engine reads local AISStream recordings and historical position CSVs from the two provider folders below. It checks up to 180 days of observations available by the earlier of planning time and departure. It infers a port visit from at least ten minutes at up to one knot within six km of the nearest catalogued port. A gap over an hour or an implausible jump breaks the track. Coastal land checks can exclude unresolved harbour approaches or disqualify a track. The resulting sea path connects sampled positions. The receipt of positions alone does not establish navigational safety, actual fuel use, or an exact berth call.

* **VesselFinder**: place a licensed historical positions CSV in `data/raw/vesselfinder/`. Supported headers are `MMSI,TIMESTAMP,LATITUDE,LONGITUDE,SPEED,TYPE,NAME` (case-insensitive). Timestamp is UTC, coordinates are decimal degrees and speed is knots. Include slow positions at both ports. TYPE and NAME are optional for single-vessel routes. [Historical position exports](https://www.vesselfinder.com/historical-ais-data)
* **MyShipTracking**: set `MYSHIPTRACKING_API_KEY` in the local environment to fetch a historical track. The following example requests positions covering TCI Arjun's recorded Chennai and Port Blair calls in November 2026. The provider charges credits for requests and provides terrestrial coverage. The downloader writes the received positions to `data/raw/myshiptracking/` and the planner checks them at the next calculation. [Actual port calls](https://www.myshiptracking.com/vessels/tci-arjun-mmsi-419000938-imo-) · [Track API and coverage](https://api.myshiptracking.com/docs/vessel-historical-track-api)

```powershell
.\.venv\Scripts\python.exe -m scripts.fetch_voyage_track 419000938 2026-11-25T15:00:00Z 2026-11-29T09:00:00Z --name "TCI Arjun" --vessel-type cargo
```

Only after all three recorded options fail does the planner build a baseline. It checks a preliminary sea path for passages through both ends of a published lane and follows the centre of the lane in the direction of travel. It connects the lane segments and port approaches using historical traffic where available. Optimal candidates use the same lane segments. The website identifies recorded AIS sections, published lanes and estimated connections. The previously published 7.65% comparison used the original grid baseline.

The regional references cover the two separate southwest India corridors in [DG Shipping MS Notice 11/2020, Appendix I](https://dgma.gov.in/download/1758280298_68cd3a6a5388c_1754195380-688ee5b4e8cea-202007020458448547341ms-notice-11of2020final.pdf) and the portion of the Dondra Head lanes between 80°25′E and 80°45′E described in [the published survey, Figure 7 and Table 2](https://www.academia.edu/104226403/Preliminary_Results_of_Surveys_to_Investigate_Overlap_Between_Shipping_and_Blue_Whale_Distribution_Off_Southern_Sri_Lanka). These are static planning references. The prototype does not verify vessel-specific depth clearance or current notices to mariners.

When no complete AIS itinerary qualifies, the planner estimates connectors with the World Bank / IMF commercial ship-density layer. The regional derivative sums hourly reports from January 2015 through February 2021 into 0.05° cells. Counts include stationary vessels. They describe historical activity and cannot establish a vessel's destination, direction or present-day depth clearance. Dijkstra weights physical distance by a factor from 1 to 1.10, favouring cells with more reports. Positive cells are ranked by regional density. The preference saturates at the 95th percentile to limit the pull of anchorages. Fuel and distance always use the physical length of the selected path. Connectors without traffic data use geographic distance. [World Bank dataset and CC BY 4.0 attribution](https://datacatalog.worldbank.org/search/dataset/0037580/global-shipping-traffic-density)

The fallback can retain continuous AIS fragments from a single ship with independently observed calls at both ports in the requested order. Intervening gaps must be at most 24 hours and compatible with the existing speed checks. Of the eligible partial passages it considers the one with the greatest observed distance. Only forward-running, land-clear pieces that fit an open connector are retained. The result identifies the pieces separately from estimated geometry.

The offline cache covers 54°E–101°E and 6°S–31°N. To reproduce it, download the **Ship Density - Commercial** ZIP from the World Bank link above, install `scripts/requirements-data.txt`, and run `python -m scripts.prepare_commercial_traffic path/to/archive.zip`. The derived file retains the source archive SHA-256. Route requests do not download the global raster.

The optimizer probes both sides of up to three high-fuel open-water stretches with 15 km and 35 km lateral offsets. Each alternative keeps the original endpoints, required stops and published lane segments, passes the geographic exclusions, and is evaluated with the existing voyage-time fuel model and forecast coverage rules.

### Cargo routes between India and Sri Lanka

For an ocean-going cargo voyage from Mangaluru to Port Blair, the regional planner routes around the southern coast of Sri Lanka. Pamban Pass and the shoals of Adam's Bridge do not provide a deep-water passage into Palk Bay. The baseline, fuel-optimised candidates and recorded legs all exclude this crossing. Saved comparisons that used the shortcut require recalculation. The exclusion models one documented obstacle. Depth and under-keel clearance elsewhere still require nautical charts and ship-specific checks. [Tamil Nadu Maritime Board, Pamban Port](https://tnmaritime.tn.gov.in/en/ports/government-port/pamban-port/details/) · [Sethusamudram Corporation annual report 2024–25](https://shipmin.gov.in/sites/default/files/Annual%20Report%20SCL%20english.pdf#page=4)

## November 13 implementation update

### Multiple forecast models

For each route query, Open-Meteo supplies [Météo-France, NOAA GFS Wave and ECMWF WAM marine data](https://open-meteo.com/en/docs/marine-weather-api) and wind from [NOAA GFS](https://open-meteo.com/en/docs/gfs-api) and [ECMWF IFS](https://open-meteo.com/en/docs/ecmwf-api). The app requests these models explicitly. They share one delivery service. Surface currents use the Météo-France current product. Regional background fields still use Open-Meteo Best Match.

Each hourly estimate uses available models with valid units, a nonnegative magnitude and a paired direction at the same forecast time. Zero magnitudes may omit direction. The planner averages valid wind speeds and wave heights and uses a magnitude-weighted circular mean for direction. When the directional sum cancels exactly it keeps the first valid direction. An absent model casts no vote. There is no extrapolation beyond the grid hours. The model range shown in the UI is the mean of maximum minus minimum across overlapping forecast points and hours. It measures disagreement. Assessing accuracy requires matching forecasts with later observations.

The planner also tests lateral offsets of 4, 10, 20 and 35 km where the spacing of the route points allows. The two leading paths share a 60-second detour search budget. The search finishes early when the alternatives are complete. It keeps the lowest estimated fuel arrival at each sampled point and uses the corresponding arrival time to look up conditions on the next segment. It protects intermediate stops and fixed lanes, checks for blocked segments and replays the entire candidate before comparing it with the baseline. This is a bounded search. It can miss paths that depend on reaching the same position at another time.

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
| Waves push against ships | Named ships use hull dimensions, wave height, period and relative direction. Custom rates use the simpler height and direction adjustment. |
| Wind affects voyages | Actual 10 m forecast wind and apparent wind enter an explicit added-resistance calculation. Default windage is illustrative, not calibrated. |
| Static planning can waste fuel | Compare a recorded or clearly labelled modelled baseline with forecast-aware candidates under identical inputs. The baseline source displayed for each comparison identifies how the path was obtained. |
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
5. The model rejects impossible progress against currents. For custom fuel input, the wind model uses a generic frontal area of 800 m², drag coefficient 0.8, propulsion efficiency 0.65 and fuel coefficient 185 g/kWh. Named profiles use the hull and engine settings above. Both models require vessel calibration and exclude wind propulsion credits.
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

Green Route checks which side of the coastline serves each port at both ends of the voyage. Where the model can resolve the harbour, it follows nearby connected water from the port marker to the buffered offshore grid. A small inland catalogue offset is allowed only at an unambiguous shore. Every plotted segment clears the buffered coastline. Recorded ship positions must also pass a coastal-access check at every port call, including intermediate stops.

For Port Blair the estimated passage uses [N8 outer anchorage east of Ross Island](https://indiacode.ecourtsindia.com/doc/e2567666-2785-44d2-90d3-45eea2a0317c.pdf). For Kolkata the sea-passage reference is the [Eastern Channel Light Vessel at Sandheads](https://smportkolkata.shipping.gov.in/smpk/wp-content/uploads/2026/04/KOLKATA-June-2026-2.pdf). The inner harbour or river passage is excluded from both routes' totals. The website marks and names each endpoint. If the model cannot identify a connected harbour-side approach, it explains the limitation. Savings and distances in example runs generated before this check require recalculation.

The browser allows 210 seconds for a complete route request, including forecast downloads and the detour search. The local development proxy allows 240 seconds. Identical in-flight retries share one calculation and one saved mission. A different concurrent route receives a busy response with a retry interval. A new request after completion starts a fresh calculation. Validation, unsupported-port, timeout and connection failures have distinct messages.

Frontend request checks: `node --experimental-strip-types --test frontend/lib/api.test.mjs`. Backend tests include shared retries, cancellation, busy responses, connected-offshore fallback, land avoidance and the approach-distance bound.
