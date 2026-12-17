# Green Route to Port Blair at 12 knots

**Restoring the earlier baseline raised the estimated saving on both detailed routes. The optimal tracks and their estimated fuel use stayed identical.** The increase comes from keeping bends in the traffic grid that the previous baseline calculation removed.

## Detailed route checks

Both versions used the same saved regional and corridor forecasts for each origin. The restored baseline matched the original route point by point. The optimizer still tested the shortened baseline from the previous version as a candidate. All paths end at the N8 outer anchorage east of Port Blair. The remaining shore connection is excluded.

| Origin | Previous baseline (t) | Restored baseline (t) | Optimal in both runs (t) | Before | Restored | Fuel saved against restored baseline (t) |
|---|---:|---:|---:|---:|---:|---:|
| Mangaluru | 113.6114 | 114.2144 | 113.2915 | 0.28% | 0.81% | 0.9229 |
| Chennai | 57.7621 | 58.9256 | 57.6302 | 0.23% | 2.20% | 1.2954 |

Restoring the original connections adds 13.74 km to the Mangaluru baseline and 29.48 km to the Chennai baseline. The Mangaluru lateral search reached its time limit in both runs. The resulting fuel difference includes the effect of shorter geometry and cannot be attributed entirely to weather.

## Comparison across the mainland catalogue

The survey used the same 360-location weather and marine grid in both versions. This grid differs from the detailed corridor forecasts above, so compare results within each test. The 46 entries include Mumbai under two names. The inactive Trivandrum pier had no supported cargo route. All 45 other entries had complete forecast coverage and used estimated traffic-based baselines. No complete recorded AIS voyage qualified.

| Coast | Highest previous saving | Highest restored saving |
|---|---|---|
| West | Navlakhi (1.52%) | Navlakhi (1.72%) |
| East | Machilipatnam (2.30%) | Machilipatnam (2.52%) |

The planned departure was **12 December 2026 at 11:30 IST (06:00 UTC)**. All routes used 12 knots through the water, a reference burn of 20 tonnes per day, a 100 km forecast radius and the same fuel model. Each route samples conditions at its predicted arrival time along the path. No departure shifts, waiting time or slower speeds contribute to the results below.

The calculation uses 100 × (baseline fuel − optimal fuel) / baseline fuel. The fixed-path column uses the restored baseline and the previous optimal fuel, with both values available to four decimal places. The rerun column uses the actual new search. Negative changes in optimal tonnes mean the selected route used less modelled fuel. Values are estimates for the modelled passage. They cannot establish measured ship savings or forecast accuracy.

### Search variability

The optimal fuel was unchanged to four decimals for 41 of 45 entries. The previous survey reported 5 search limits and the restored survey reported 26. The restored survey overlapped with other verification work. Time budgets can affect the paths explored, so a different selected route alone cannot establish an improvement in the search algorithm. A second run checked all four cases where optimal fuel changed and the leading entry on each coast, one at a time. The main results retain the original runs regardless of which one scored better.

| Origin | Previous optimal (t) | Restored run optimal (t) | Repeat optimal (t) | Repeat saving | Repeat limited |
|---|---:|---:|---:|---:|---|
| Alleppey | 93.5100 | 93.2215 | 93.2215 | 1.54% | No |
| Porbandar | 156.1465 | 155.9975 | 155.9975 | 1.44% | Yes |
| Machilipatnam | 55.7139 | 55.7139 | 55.7139 | 2.52% | Yes |
| Mandvi | 163.5355 | 163.7598 | 163.5355 | 1.10% | Yes |
| Vadinar Terminal | 164.6057 | 164.2726 | 164.2726 | 1.17% | Yes |
| Navlakhi | 165.8175 | 165.8175 | 165.8175 | 1.72% | Yes |

The repeat reproduced the first restored run’s optimal fuel for Alleppey, Porbandar, Vadinar Terminal. The repeat returned to the previous optimal fuel for Mandvi.

### Same-departure results by port

| Coast | Origin | Previous | Fixed path | Rerun | Change in optimal fuel (t) | Rerun limited |
|---|---|---:|---:|---:|---:|---|
| East | Chennai | 0.20% | 2.18% | 2.18% | 0 | No |
| East | Cuddalore | 0.58% | 1.30% | 1.30% | 0 | No |
| East | Gopalpur | 0.19% | 0.30% | 0.30% | 0 | Yes |
| East | Haldia Port | 0.82% | 1.88% | 1.88% | 0 | Yes |
| East | Kakinada | 0.57% | 0.97% | 0.97% | 0 | No |
| East | Kamarajar Port | 0.14% | 2.23% | 2.23% | 0 | No |
| East | Karaikal Port | 0.64% | 0.75% | 0.75% | 0 | No |
| East | Kolkata | 0.49% | 1.59% | 1.59% | 0 | No |
| East | Machilipatnam | 2.30% | 2.52% | 2.52% | 0 | Yes |
| East | Nagappattinam | 0.51% | 0.84% | 0.84% | 0 | No |
| East | Paradip | 0.53% | 0.81% | 0.81% | 0 | No |
| East | Pondicherry | 0.53% | 1.41% | 1.41% | 0 | No |
| East | Tuticorin | 1.03% | 1.17% | 1.17% | 0 | No |
| East | Visakhapatnam | 1.22% | 1.70% | 1.70% | 0 | No |
| West | Alleppey | 0.98% | 1.23% | 1.54% | -0.2885 | No |
| West | Azhikal (Azhikkal) | 0.34% | 0.66% | 0.66% | 0 | No |
| West | Bedi | 1.10% | 1.32% | 1.32% | 0 | Yes |
| West | Belekeri | 0.37% | 0.88% | 0.88% | 0 | Yes |
| West | Beypore | 0.54% | 0.78% | 0.78% | 0 | Yes |
| West | Bhavnagar | 0.31% | 1.15% | 1.15% | 0 | Yes |
| West | Calicut (Kozhikode) | 0.48% | 0.72% | 0.72% | 0 | Yes |
| West | Dahej | 0.34% | 1.05% | 1.05% | 0 | Yes |
| West | Hazira | 0.37% | 1.14% | 1.14% | 0 | Yes |
| West | Jawaharlal Nehru Port | 0.50% | 1.17% | 1.17% | 0 | No |
| West | Kandla | 1.18% | 1.49% | 1.49% | 0 | Yes |
| West | Karwar | 0.48% | 0.98% | 0.98% | 0 | Yes |
| West | Kochi | 0.94% | 1.18% | 1.18% | 0 | No |
| West | Kolachel | 0.56% | 0.80% | 0.80% | 0 | Yes |
| West | Magdalla | 0.39% | 1.06% | 1.06% | 0 | Yes |
| West | Mandvi | 0.95% | 1.10% | 0.96% | +0.2243 | Yes |
| West | Mangaluru | 0.29% | 0.75% | 0.75% | 0 | No |
| West | Marmagao | 0.47% | 1.00% | 1.00% | 0 | Yes |
| West | Mumbai | 0.89% | 1.33% | 1.33% | 0 | No |
| West | Mumbai (Bombay) | 0.35% | 0.85% | 0.85% | 0 | Yes |
| West | Mundra | 0.98% | 1.17% | 1.17% | 0 | Yes |
| West | Navlakhi | 1.52% | 1.72% | 1.72% | 0 | Yes |
| West | Okha | 0.85% | 1.15% | 1.15% | 0 | Yes |
| West | Panaji | 0.45% | 0.96% | 0.96% | 0 | Yes |
| West | Pipavav Bandar | 0.50% | 1.14% | 1.14% | 0 | Yes |
| West | Porbandar | 1.07% | 1.35% | 1.44% | -0.1490 | No |
| West | Quilon (Kollam) | 0.81% | 1.14% | 1.14% | 0 | Yes |
| West | Ratnagiri | 0.56% | 1.16% | 1.16% | 0 | No |
| West | Sikka | 0.71% | 0.93% | 0.93% | 0 | Yes |
| West | Vadinar Terminal | 0.80% | 0.97% | 1.17% | -0.3331 | Yes |
| West | Veraval | 0.86% | 1.28% | 1.28% | 0 | Yes |

[Paired results with forecast hashes](PORT_BLAIR_RESTORED.json) · [Previous survey](PORT_BLAIR_MULTI_MODEL.json) · [Routing method](GREEN_ROUTE.md) · [Survey script](../scripts/check_port_blair.py)

To reproduce the restored survey locally, use the saved grid from this comparison. Fresh forecasts may give different estimates.

    python scripts/check_port_blair.py --grid .run/forecast-review/expanded.json --departure 2026-12-12T06:00:00Z --output .run/restored-baseline/replay.json --workers 4
