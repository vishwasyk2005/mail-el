# Fleet Impact

Open [Fleet planner](http://127.0.0.1:8000/?view=fleet) to choose routes for a trial. The [daily port-call estimates](http://127.0.0.1:8000/?view=fleet&case=ports) show individual ship reports and exclusions. The [AIS daily totals](http://127.0.0.1:8000/?view=fleet&case=ais) still require continuous position records. Keep the views separate because the same sailing can appear in several places. Dates use Indian Standard Time. A blank means the saving is unknown. Zero means the model found no saving.

## How much is the saved fuel worth?

Select **Est. money saved** to see the tonnes, fuel prices, exchange rate and sources. Overview counts the latest run for each directional port pair only when its forecast evidence qualifies. The fleet planner counts assessed trips for the selected arrival period. The two totals cover different samples and can overlap.

The app multiplies the saved metric tonnes of each fuel by its [Mumbai delivered price](https://commodityscope.com/places/mumbai) in US dollars, then converts to rupees at the [FBIL reference rate published by RBI](https://www.rbi.org.in/). It includes increases in auxiliary fuel as costs and rounds the result after aggregation. The displayed tonnes and unit rates can be rounded. A dash indicates insufficient evidence or missing inputs.

| Model fuel | Price benchmark | USD/t on 16 Dec 2026 | CommodityScope series |
|---|---|---:|---|
| Heavy fuel oil or unspecified fuel | Very low sulphur fuel oil, 0.5% | 824.92 | CS-BUNK-INBOM-VLSFO05-DLV |
| Marine diesel oil | Marine gas oil, 0.5% | 1,394.30 | CS-BUNK-INBOM-MGO05-DLV |
| Low-sulphur marine gas oil | Marine gas oil, 0.1% | 1,402.10 | CS-BUNK-INBOM-MGO01-DLV |

The bundled exchange rate is ₹92.1442 per US dollar on 17 Dec 2026. These benchmarks estimate the replacement cost of saved fuel at the quoted dates. They do not establish actual purchase prices, a national average, or net voyage profit.

For automatic updates, configure `COMMODITYSCOPE_API_KEY` in the server environment with access to all three [price feeds](https://commodityscope.com/tools/api) and restart the app. With a key, the server checks the feeds and RBI at startup and every six hours. Reload the dashboard to see newly downloaded values. If an update fails, the last complete dated prices remain visible. Without a key the app uses a saved price set.

## Which routes should we try first?

The [planner](../frontend/lib/fleet.ts) uses assessed passages with reported arrivals in the last 7, 14 or 30 days. Each direction counts as a separate route. Choose up to five routes for a trial.

- **Repeat savings** removes the single largest saving on each route, then ranks by the remaining tonnes saved. A route needs another sailing and positive remaining savings to qualify. This tests how dependent a ranking is on one good trip. Several sailings can still share similar weather.
- **Total fuel saved** ranks by the total tonnes saved across all sailings. A route with a single sailing can qualify.
- **Pilot results** include every assessed sailing on the selected routes. All other sailings keep their baseline fuel. Dividing the pilot savings by all baseline fuel gives the sample-wide reduction. Dividing by all potential savings gives the share of the opportunity covered. The planner shows both percentages separately. It assumes each route takes one trial slot, independent of operating cost.
- **Later trips** checks the same ranking rule again using only the first two thirds of calendar days, rounded down. The planner fixes the picks using arrivals in that earlier period. It then checks trips that departed on or after the split and arrived within the remaining period. Trips that span the split are left out of this check. The picks can differ from those for the full sample. This is a retrospective comparison using a monitored sample selected with knowledge of published port histories. It cannot validate future savings or actual fuel burn.

The route network draws the most recent assessed Green Route in each direction for the selected period. The ranking and totals use all assessed trips. Select a route on the map or search for a port in **Route priorities**. **View trips** opens the list of sailings. Select a sailing for its daily comparison and source. **Plan route** fills in the same port pair and reference container ship at 12 knots in Green Route. Choose a new departure before running the optimizer. **Export plan** saves the route ranking, selected routes, model assumptions, fuel and CO₂ estimates as a CSV.

The savings chart switches between daily and cumulative tonnes. Grey marks indicate missing comparisons. The cumulative total carries forward the last known amount across those dates. Select a date to see the arrivals and any excluded passages. The four small charts show the running weighted fuel percentage, cumulative fuel saved, daily CO₂ avoided and daily number of assessed trips.

## How the wider route search affects the 30-day total

The [second search](../backend/services/fleet_paths.py) keeps the original reference path and previously selected path for each assessed trip. It considers routes from other simulations with the same directed ports and reference geometry, plus detours and combinations of sections. These are simulated paths. The public port calls supply the arrival and departure records but do not say which track a ship followed.

The planner samples water on either side of a path at offsets up to 90 km, then repeats at finer spacing. It uses a dynamic programming search to link these choices using a midpoint estimate at the expected crossing time. It also tries clear shortcuts and detours around stretches with high fuel demand. Candidate paths must retain both approaches and lane crossings. The final comparison integrates the complete course using the original hourly weather, engine limits, speed of 12 knots, endpoints and departure time. Only a lower, fully covered fuel total from a matching snapshot can replace the previous result. An unchanged trip still contributes to the fleet total.

For 18 November through 17 December 2026 the [per-trip results](fleet_path_comparison.csv) cover 51 trips. The search evaluated 1,142 eligible paths counting each path once per trip. It improved 42 results. Two other cases had replacement weather and kept their original totals. Baseline fuel remained 1,084.044 tonnes. Selected fuel fell from 1,061.405 to 1,059.365 tonnes, bringing the estimated reduction from 2.09% to 2.28%. The planning model cannot establish actual fuel use.

Run `python -m scripts.search_fleet_paths` with the original local weather archive to rebuild the [saved comparisons](../data/processed/fleet_cases/fleet_path_search.json). Each result is tied to the original dates, paths, fuel, vessel profile and weather identifier. The planner reads matching results locally. Newly assessed voyages use the extra search during port-call refresh. No hardware savings or adjustments to AIS records enter the calculation.

## Comparing routes at equal speeds before the wider search

Fleet Impact reports routing alone at 12 knots. The separate [speed study](../scripts/compare_fleet_speeds.py) holds the departure, port endpoints, vessel and speed constant within each comparison. It uses the historical weather for the trip and samples conditions at the time each path reaches each position. Two archived records used replacement weather downloads. Both original 12-knot fuel totals had to match within 0.1 kg. No equipment benefit, departure shift or credit for lowering one ship's speed enters the percentage.

For 18 November through 17 December 2026, 51 trips qualified. Each speed case compares the original baseline with the lowest modelled fuel among that baseline, stored alternatives sharing the same directed baseline, and additional open-water detours. The search preserves the terminal approaches and avoids changing protected lane crossings. It is a bounded search. Fleet saving equals the total fuel difference divided by the total baseline fuel at the same speed.

- Run `python -m scripts.compare_fleet_speeds` for the [published-rate trials](fleet_equal_speed_trials.csv). The 8.3 m draft rates and 3 tonnes per day for a generator come from the [reference vessel sheet, page 2](https://www.norseship.com/db/TC%20Chattanooga.pdf#page=2). The best complete result was 2.09% at 12 knots. Two baselines exceeded the 8,730 kW engine rating at 18 knots, so the study omits that full-fleet percentage.
- Run `python -m scripts.compare_fleet_speeds --slow` for the [lower-speed sensitivity check](fleet_low_speed_sensitivity.csv). At 8 to 11 knots the main engine rate is assumed to be 10 times the square or cube of the speed ratio to 12 knots, plus 3 tonnes per day for the generator. The best figure at 8 knots was 2.53% or 2.57%, depending on the assumption. The [low-speed research](https://backend.orbit.dtu.dk/ws/files/275680891/Assessment_of_Ships_Speed_Power_Relationship_at_Lower_Sailing_Speeds.pdf) discusses why extrapolation is uncertain. These assumptions do not validate the engine's low-load fuel type or operating limits.
- Run `python -m scripts.compare_fleet_speeds --example` for the [individual full-search check](chennai_equal_speed_check.csv). This manually selected high-saving passage left Chennai on 5 December 2026 at 06:25 IST. The standard custom-rate planner uses a simpler wave and wind model than the vessel-specific fleet study. At 9 knots the custom-rate search returned about 10% versus an estimated baseline. It took about 39 hours at sea, while the reported port calls were 27 hours and 38 minutes apart. This simulated schedule would miss the reported arrival.

The two fleet studies read the rolling local port-call report and require the corresponding historical weather files. The individual check uses a fixed saved trip. Original fuel use on the ships was never measured by this project.

## What happens if all 51 voyages use 9 knots?

The [voyage comparison](fleet_9kn_voyages.csv) and [route totals](fleet_9kn_routes.csv) cover the same reported arrivals from 18 November through 17 December 2026. These are retrospective simulations. The operational dashboard still uses 12 knots. The 9-knot trial keeps each trip's departure, endpoints, historical weather and reference path fixed. Both paths use 9 knots through the water. The percentage divides total tonnes saved by total baseline tonnes before rounding.

| Fuel model | Baseline (t) | Green Route (t) | Saved (t) | Saving |
| --- | ---: | ---: | ---: | ---: |
| Same settings as the 9.96% example | 971.03 | 942.82 | 28.20 | 2.90% |
| Container ship with a quadratic engine estimate | 958.63 | 931.17 | 27.46 | 2.86% |
| Container ship with a cubic engine estimate | 807.71 | 784.35 | 23.36 | 2.89% |

The first search reproduced 9.96% on the 5 December Chennai to Visakhapatnam example and gave 2.45% across the sample. The second search evaluated 2,607 eligible paths across the 51 trips, counting each distinct path separately per trip. It considered other simulated paths with the same reference geometry, linked detours and shortcuts. The six routes with the largest total baseline fuel in the earlier 9-knot vessel study received three extra search passes. They account for 35 trips and 63.45% of the custom model's reference fuel. Their saving rose from 2.79% to 3.31%. Across all trips, the wider search saved another 4.40 tonnes in the custom model and improved 48 trips. The example trip reached 10.26% and took 38.90 hours compared with 27.63 hours between the port calls.

**Arrival times matter.** Only 18 optimized trips could arrive within their reported time windows. Both paths fit on 17 trips, with a combined saving of 2.02% for that subset using the custom model. The 51-trip result counts every original trip, including late arrivals. It is a comparison of individual journeys and does not establish a workable fleet schedule.

In the files, `custom` uses 8.625 tonnes per day with the simpler weather model. The `vessel` and `vessel_cubic` checks use the container ship hull and engine limits. They assume a main engine rate of 10 times the square or cube of 9/12, plus 3 tonnes per day for the generator. The 9-knot rates are extrapolated. Each model scores the same candidate set on its own terms. The first-search column replays the original custom search path under each model. Two trips marked `restored` use a replacement archive for both routes. Excluding those two gives 2.93% for the other 49 trips in the custom model. The source links provide port calls only. The simulated paths and fuel totals remain unverified by onboard measurements.

Run [the study](../scripts/study_nine_knots.py) with `python -m scripts.study_nine_knots` using the original local port-call report and weather archive. The script keeps intermediate data in `.run/fleet-nine-knots`. Use `--resume` for an interrupted run with unchanged inputs. Before exporting it replays the saved paths and checks speeds, fuel, travel time, weather coverage and route geometry.

## Estimating potential savings with only the two port calls

1. **Identify a sailing.** The [monitor](../backend/services/fleet_calls.py) checks 42 public container ship histories on Skypace. The December expansion added 25 ships with a domestic port pair, including [SSL Mumbai](https://skypace.com/vessels/ssl-mumbai) and [Ever Brave](https://skypace.com/vessels/ever-brave). These ships were selected before calculating savings. The monitor matches the IMO ship number and vessel class. It accepts two adjacent supported Indian ports within the latest published history, with a departure and a subsequent mooring or reported arrival. The elapsed time must be at most ten days and the arrival must be within the last 30 Indian calendar days. Schedules, ETAs and anchorage alone do not qualify. Unknown and foreign calls break the sequence. Duplicate departures count once and conflicting times are excluded.
2. **Simulate both routes.** Use the recorded departure time, identical model endpoints and the same [reference container ship](GREEN_ROUTE.md) at 12 knots through water. The baseline uses historical [commercial traffic density](https://datacatalog.worldbank.org/search/dataset/0037580/global-shipping-traffic-density) to estimate a sea route. Green Route searches alternatives. The exact offshore course, loading, speed and fuel burn of the reported ship remain unknown. The simulation excludes waiting and port operations.
3. **Match the weather to the sailing.** Download past hourly [wave and current fields](https://open-meteo.com/en/docs/marine-weather-api) and [wind](https://open-meteo.com/en/docs) from Open-Meteo along the corridor. Both routes use one snapshot, sampled at their simulated passage times. Both must finish by the analysis cutoff, pass coastline checks and have complete model coverage within the 100 km sampling limit. This retrospective comparison uses information retrieved after departure. It cannot show what a captain could have predicted before departure.
4. **Group by arrival.** Assign the whole simulated passage to its reported arrival date. Add the baseline and optimized fuel separately across eligible rows. Subtract optimized fuel from baseline fuel, divide by total baseline fuel and multiply by 100. The existing fuel model calculates CO₂ for both routes using its fuel-specific emission factors. This sample of monitored ships cannot establish a national total.

**Timing check.** For this prototype, nominal hours equal the baseline distance in nautical miles divided by 12. Exclude a pair when the reported elapsed time is less than 40% of nominal hours or exceeds twice the nominal hours plus one day. This screening rule can exclude genuine delays. It cannot prove that no intervening call was missed.

For example, the [12 December view](http://127.0.0.1:8001/?view=fleet&day=2026-12-12) includes [ONE MOTIVATOR](https://skypace.com/vessels/one-motivator), [WAN HAI 312](https://skypace.com/vessels/wan-hai-312) and [DP WORLD INDUS](https://skypace.com/vessels/dp-world-indus) in the [saved sample](../data/processed/fleet_cases/port_pairs.json). The public histories change over time. The separate case study below uses forecasts downloaded before departure, so its estimate can differ for the same passage.

**Refresh port calls** starts a background check at most once every 15 minutes per running server. It reuses completed comparisons for unchanged calls, replaces revised histories and retains dated records if a source fails. Failed weather checks can be retried on the next refresh. The local report and historical model cache stay under `data/cached/fleet/port_pairs`. They never populate the AIS or operational weather archives. The CSV covers the last 30 days and labels the simulation assumptions.

## A documented Indian voyage

Open the [Chennai to Visakhapatnam case study](http://127.0.0.1:8001/?view=fleet&case=indus). [Rynda](https://rynda.io/vessels/9571325-dp-world-indus) reports that DP WORLD INDUS (IMO 9571325, MMSI 419002142) completed the passage on 11–12 December 2026. It lists 328 nm and a 13.7 kn average. [Skypace](https://skypace.com/vessels/dp-world-indus) lists an 08:26 IST departure from Chennai and mooring at 13:08 IST the next day. [EconDB voyage 649](https://www.econdb.com/maritime/voyage/740981/649%20Mundra%20to%20Cochin%20-%20Internal%20India%20Feeders%20Connection/) corroborates the port sequence. Port boundaries and timestamps vary by tracker. Their public histories roll forward over time.

The [case record](../data/processed/fleet_cases/dp-world-indus-649.json) retains three local AISStream positions around departure. [MyShipTracking](https://www.myshiptracking.com/vessels/dp-world-indus-mmsi-419002142-imo-9571325) also showed the ship leaving Chennai. These sources establish the voyage, but the project lacks a continuous offshore AIS track and measured fuel logs. The case does not create an AIS import, daily fleet entry or Mission Impact record.

The **separate simulation** uses the same ports and departure for two planned courses. The baseline is an estimated water route informed by [World Bank traffic density](https://datacatalog.worldbank.org/search/dataset/0037580/global-shipping-traffic-density). The model's 336.89 nm baseline differs from the published distance. Both courses use the [Chattanooga profile](GREEN_ROUTE.md) at 12 kn. The estimated saving of 0.427 t (2.51%) is relative to this model baseline only. It cannot establish what DP WORLD INDUS would have saved.

For reproducibility, the [frozen weather file](../data/processed/fleet_cases/chennai-20261211.json.gz) contains the latest archived pre-departure sample per grid cell in the study area (11–19.8° N, 78–85.4° E) within 48 hours of departure, including the [Open-Meteo Marine](https://open-meteo.com/en/docs/marine-weather-api) and [wind](https://open-meteo.com/en/docs) Best Match responses. The standard 24-hour window provided only 92.1% baseline coverage. Expanding the download window for the case study filled that gap while retaining the 100 km sampling limit and valid-time checks. The oldest included download was approximately 35 h 44 min before departure. Daily assessments retain the original 24-hour limit.

Run `python -m scripts.replay_chennai_case` in the project environment to regenerate [the comparison](../frontend/lib/chennai-replay.json) using the saved inputs. It checks the forecast digest, runs the standard and extended comparisons and checks both modelled routes. The time-limited search can assess a different number of candidates on another computer. Rebuild the frontend after regenerating the file.

## What the AIS daily totals mean

The dashboard estimates the full potential savings for voyages **arriving** on each day. For example, a passage from Monday to Friday contributes once on Friday. This is different from estimating the fuel actually burned during Friday's 24 hours. Neither an AIS position nor a port call tells us the fuel consumed.

- Regional observations cover nearby international waters. The near-port count deduplicates ship IDs within 25 km of a listed Indian port. Neither count is a count of completed Indian voyages.
- Two different Indian port calls require positions at no more than 1 kn within 6 km of a port for at least 10 minutes. Observed foreign calls separate voyages. Time gaps over an hour or implausible jumps break a track. Only the usable at-sea portion of an identified passage enters the model. Repeat uploads, clicks and page refreshes cannot create extra legs from the same observations.
- The fleet comparison passes exactly one recorded leg into [Green Route](GREEN_ROUTE.md). There is no comparison with a different historical ship, a joined voyage, traffic-density route or a selected high-burn track. Harbour, coastline and shallow-crossing checks still apply.
- Both candidates start at the recorded departure time with identical endpoints and a 12 kn speed through water. The baseline follows the ship's recorded course at that hypothetical speed. The model does not reproduce the ship's measured speed changes, loading, engine performance or actual fuel use.
- Container ships use Chattanooga, tankers use Damia Desgagnés and bulk carriers use Jinling Confidence as class proxies. Generic cargo, unsupported and unknown classes are excluded. Each profile has an uncalibrated hull response. The passage planner rejects excessive engine demand.
- Regional Open-Meteo downloads are preserved as the app runs. The fleet replay combines regional and available route downloads from the 24 hours before sailing. It also checks the download time of each model sample, the valid time throughout the modelled passage and a 100 km sampling limit. Today's conditions cannot fill an old voyage. Green Route requires current, wind and wave coverage for both courses. These checks do not establish forecast accuracy.
- Totals use segment-level fuel values. Percentage saving equals the fleet fuel difference divided by the summed baseline fuel. CO₂ uses the fuel factors in the [vessel profiles](GREEN_ROUTE.md). A ship with zero saving stays in the calculation. The result covers assessed arrivals only. A partial sample cannot be extrapolated to the Indian fleet.

## Importing historical positions

Choose **Import AIS** and provide a dataset or provider name and UTF-8 CSV. One file can contain multiple vessels and voyages. Use the template in the tab. Use up to 20 MB per file and split larger archives. Include India and surrounding waters only, ideally one observation every 5–15 minutes with full port stays.

| Column | Meaning |
| --- | --- |
| mmsi | Nine-digit vessel identity |
| timestamp | Observation time in UTC, preferably ISO 8601 with Z |
| latitude, longitude | Decimal degrees |
| speed | Speed over ground in knots |
| type | Documented vessel class, ideally container, tanker or bulk carrier. An AIS type in the 80s identifies a tanker. A generic code in the 70s alone cannot distinguish container from dry bulk. |
| name | Optional vessel name |

The source name is user supplied. Check the provider and vessel particulars before relying on imported data. Uploads are local to this project's Fleet Impact archive under `data/cached/fleet/imports`. They do not replace the Green Route baseline data. For the rolling archive the app also reads existing AISStream recordings and track exports under `data/raw/vesselfinder` and `data/raw/myshiptracking`. Use a local trusted installation for vessel data.

Choose **Refresh & analyse** to assess pending voyages in the 30 days through the selected date. Recent arrivals are also checked hourly while the backend is running. A voyage with no archived departure forecast stays excluded even after a successful position import. Archived Open-Meteo bundles use the same format as `data/processed/route_forecasts.json` and can be restored to `data/cached/fleet/forecasts` with their original download and validity times. Source downloads and cached results stay local. Detailed decisions and source names appear in the voyage log.

## Sources checked

- [India's Directorate General of Lighthouses and Lightships](https://www.dgll.gov.in/about-DGLL/Service-reminders/nais) describes India's National AIS network. The public description does not supply a complete historical fleet export.
- [AISStream](https://aisstream.io/documentation) is the project's live regional collector. Recording depends on receiver coverage, feed availability and the local process running. The provider announced a shutdown on 31 December 2026 UTC. Local files remain usable.
- [VesselFinder historical AIS](https://www.vesselfinder.com/historical-ais-data) offers terrestrial and satellite position reports. Request positions and vessel types including port stays. [MyShipTracking](https://api.myshiptracking.com/docs/vessel-historical-track-api) needs authorised API access and only offers terrestrial positions on that endpoint. The project includes `scripts/fetch_voyage_track.py` for that provider. No subscription or report was purchased.
- The separate Indian port activity panel uses Kpler, UN Global Platform and [IMF PortWatch](https://portwatch.imf.org/pages/faqs) via a [public research archive](https://github.com/yieldchaser/Shipping/blob/main/docs/DATASETS.md). The [snapshot](../data/processed/fleet_port_calls.json) stores the source file URL, SHA-256 and derived daily summaries. It filters India, groups by UTC day, checks the same 37 source ports and totals each reported port once. The period spans 5 November through 4 December 2026. The archive lacked 7 November, so that date has a blank value. International traffic is included. These aggregates never enter the fuel calculation.

## Verification

Run `.\.venv\Scripts\python.exe -m pytest tests/test_fleet_impact.py -q` and `node --test frontend/lib/fleet.test.mjs`. The tests use isolated synthetic inputs to exercise a complete replay, no-track and missing-forecast cases, duplicate imports, day boundaries, filtering, class matching and weighted fleet totals. They never insert example voyages into the app.
