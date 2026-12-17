# Green Route at 12 knots with multiple forecast models

**No tested departure met the target.** These are illustrative fuel estimates for voyages to the N8 outer anchorage east of Port Blair. All 45 comparisons used estimated traffic-based baselines because no complete AIS voyage qualified. There are two Mumbai entries in the catalogue. The project marks the Trivandrum entry as an inactive pier.

Both paths use 12 knots through the water, a reference burn of 20 tonnes per day and a scheduled departure of 12 December 2026 at 11:30 IST (06:00 UTC). All forecasts were downloaded before departure.

## Comparison on the 360-location grid

The planner evaluated 472 covered combinations of departure time and origin. It compared both routes at the original time, then replayed a shortlist of up to four paths every six hours for up to 72 hours. It dropped times without a feasible, covered baseline. These tests exclude fuel used while waiting. Arrival can be later.

| Coast | Target | Highest route saving at the planned time | Highest saving including timing |
|---|---:|---|---|
| West | 6–7.5% | Navlakhi · 1.52% | Navlakhi · 1.52% (+0 h) |
| East | 5–5.75% | Machilipatnam · 2.30% | Machilipatnam · 3.13% (+18 h) |

The best percentage for routes starting together across the alternative departure times was 1.89% from Navlakhi at +6 hours and 2.48% from Machilipatnam at +18 hours. The Navlakhi delayed trip actually consumed more than its original optimal plan. This is why the planner minimizes fuel in tonnes.

## Isolating the effect of the new search

For these two checks the planner used more detailed forecasts along the previous routes. This uses a different grid from the table above. Both old and new paths were scored with the same new forecasts for each passage. The old route is the one previously selected. The last column shows how much less fuel the new optimal path uses than that previous choice. Changing the reference path does not contribute to that number.

| Origin | Old baseline (t) | Revised baseline (t) | Old optimal (t) | New optimal (t) | Saving against revised baseline | Improvement over old optimal (kg) |
|---|---:|---:|---:|---:|---:|---:|
| Mangaluru | 114.214 | 113.611 | 113.447 | 113.291 | 0.28% | 155 |
| Chennai | 58.926 | 57.762 | 57.641 | 57.630 | 0.23% | 11 |

The Mangaluru lateral search ran into its time budget. On Chennai, replaying the earlier set of candidates on the new weather found one unselected path at 57.611 t, about 19 kg below the new result. The new search improved on the previously recommended path, but did not recover every possible alternative.

## Search limits

Five searches reported a time limit in the first survey. The table below keeps the results from a repeat with fewer simultaneous jobs separate. Both runs used the same saved grid. The first survey remains the basis for the coast-wide table.

| Origin | Repeat route saving | Repeat including timing | Time limit on repeat |
|---|---:|---:|---|
| Chennai | 0.20% | 0.90% | No |
| Visakhapatnam | 1.22% | 2.58% | No |
| Kakinada | 0.57% | 1.54% | No |
| Gopalpur | 0.19% | 1.06% | Yes |
| Machilipatnam | 2.30% | 3.13% | Yes |

## Interpretation

The baseline removes unnecessary grid bends only when direct segments shorten the connection and maintain historical traffic support. The optimizer tests lateral offsets at the expected arrival time at each waypoint. Both use the same fuel model. A shorter baseline can make the percentage smaller even when the selected ship path uses less fuel.

Open-Meteo supplied [wave and current forecasts](https://open-meteo.com/en/docs/marine-weather-api) from Météo-France, ECMWF WAM and NOAA GFS Wave, plus wind from [ECMWF IFS](https://open-meteo.com/en/docs/ecmwf-api) and [NOAA GFS](https://open-meteo.com/en/docs/gfs-api). Surface current comes from Météo-France alone. The mean range across model predictions at overlapping grid points and hours was 0.196 m for wave height and 1.106 m/s for wind speed. These differences measure model disagreement. Accuracy and actual savings require measurements.

The spatial sampling radius was 100 km. The grid and search are bounded. A search time limit can affect which paths are explored. The prototype cannot certify a globally optimal or navigationally safe passage. See the [method](GREEN_ROUTE.md), [per-departure data](PORT_BLAIR_MULTI_MODEL.json) and [survey script](../scripts/check_port_blair.py). The local grid used for the run is stored in `.run/forecast-review/expanded.json`.

## All port entries

| Port | Coast | Baseline (t) | Optimal (t) | Route only | With timing | Delay (h) | Times covered |
|---|---|---:|---:|---:|---:|---:|---:|
| Chennai | East | 57.713 | 57.598 | 0.20% | 0.90% | 12 | 13/13 |
| Cuddalore | East | 60.463 | 60.110 | 0.58% | 1.27% | 12 | 13/13 |
| Gopalpur | East | 48.839 | 48.745 | 0.19% | 1.06% | 36 | 13/13 |
| Haldia Port | East | 51.261 | 50.840 | 0.82% | 1.34% | 48 | 13/13 |
| Kakinada | East | 54.244 | 53.936 | 0.57% | 1.54% | 18 | 13/13 |
| Kamarajar Port | East | 57.376 | 57.294 | 0.14% | 0.86% | 12 | 13/13 |
| Karaikal Port | East | 61.018 | 60.630 | 0.64% | 0.81% | 6 | 13/13 |
| Kolkata | East | 46.967 | 46.735 | 0.49% | 1.01% | 24 | 13/13 |
| Machilipatnam | East | 57.027 | 55.714 | 2.30% | 3.13% | 18 | 13/13 |
| Nagappattinam | East | 61.015 | 60.703 | 0.51% | 0.70% | 6 | 13/13 |
| Paradip | East | 47.683 | 47.429 | 0.53% | 1.25% | 24 | 13/13 |
| Pondicherry | East | 59.676 | 59.358 | 0.53% | 1.19% | 12 | 13/13 |
| Tuticorin | East | 86.366 | 85.475 | 1.03% | 1.34% | 12 | 13/13 |
| Visakhapatnam | East | 52.486 | 51.846 | 1.22% | 2.58% | 24 | 13/13 |
| Alleppey | West | 94.437 | 93.510 | 0.98% | 1.24% | 6 | 13/13 |
| Azhikal (Azhikkal) | West | 107.935 | 107.573 | 0.34% | 0.34% | 0 | 13/13 |
| Bedi | West | 167.530 | 165.690 | 1.10% | 1.10% | 0 | 5/13 |
| Belekeri | West | 122.069 | 121.618 | 0.37% | 0.37% | 0 | 13/13 |
| Beypore | West | 104.139 | 103.573 | 0.54% | 0.54% | 0 | 13/13 |
| Bhavnagar | West | 154.041 | 153.568 | 0.31% | 0.41% | 18 | 7/13 |
| Calicut (Kozhikode) | West | 104.529 | 104.028 | 0.48% | 0.48% | 0 | 13/13 |
| Dahej | West | 152.654 | 152.135 | 0.34% | 0.44% | 18 | 8/13 |
| Hazira | West | 150.008 | 149.459 | 0.37% | 0.37% | 0 | 8/13 |
| Jawaharlal Nehru Port | West | 141.448 | 140.740 | 0.50% | 0.67% | 6 | 10/13 |
| Kandla | West | 169.719 | 167.722 | 1.18% | 1.18% | 0 | 4/13 |
| Karwar | West | 124.396 | 123.796 | 0.48% | 0.48% | 0 | 13/13 |
| Kochi | West | 99.596 | 98.657 | 0.94% | 0.94% | 0 | 13/13 |
| Kolachel | West | 87.015 | 86.530 | 0.56% | 1.23% | 18 | 13/13 |
| Magdalla | West | 150.829 | 150.233 | 0.39% | 0.49% | 18 | 8/13 |
| Mandvi | West | 165.110 | 163.535 | 0.95% | 1.18% | 6 | 5/13 |
| Mangaluru | West | 113.416 | 113.085 | 0.29% | 0.29% | 0 | 13/13 |
| Marmagao | West | 127.076 | 126.478 | 0.47% | 0.61% | 24 | 13/13 |
| Mumbai | West | 141.107 | 139.849 | 0.89% | 1.09% | 6 | 10/13 |
| Mumbai (Bombay) | West | 141.103 | 140.608 | 0.35% | 0.54% | 6 | 10/13 |
| Mundra | West | 165.727 | 164.101 | 0.98% | 1.14% | 6 | 5/13 |
| Navlakhi | West | 168.385 | 165.817 | 1.52% | 1.52% | 0 | 5/13 |
| Okha | West | 164.961 | 163.558 | 0.85% | 0.90% | 6 | 5/13 |
| Panaji | West | 126.531 | 125.966 | 0.45% | 0.45% | 0 | 13/13 |
| Pipavav Bandar | West | 151.181 | 150.425 | 0.50% | 0.50% | 0 | 8/13 |
| Porbandar | West | 157.831 | 156.147 | 1.07% | 1.09% | 12 | 7/13 |
| Quilon (Kollam) | West | 91.088 | 90.350 | 0.81% | 1.09% | 12 | 13/13 |
| Ratnagiri | West | 133.630 | 132.878 | 0.56% | 1.36% | 18 | 11/13 |
| Sikka | West | 166.334 | 165.153 | 0.71% | 0.74% | 6 | 5/13 |
| Trivandrum | West | — | — | Inactive pier | — | — | — |
| Vadinar Terminal | West | 165.935 | 164.606 | 0.80% | 0.89% | 6 | 5/13 |
| Veraval | West | 152.840 | 151.532 | 0.86% | 0.86% | 0 | 8/13 |
