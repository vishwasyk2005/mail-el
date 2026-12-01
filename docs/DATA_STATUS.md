# Data status

Green Route update, November 13, 2026: a new public forecast download completed at **00:53 UTC**, with 126 regional marine and 126 wind locations and returned hourly slots through November 22 at 23:00 UTC (field-specific nulls remain). The running backend now automatically refreshes six-hour-old downloads and retrieves additional route-area samples. Consult `/api/routes/forecast-status` for current freshness rather than treating the historical acquisition validation below as live status. Download time, forecast valid time and measured accuracy are separate concepts. See [Green Route updates and limits](GREEN_ROUTE.md).

Validated: 2026-09-12T13:37:37.910490+00:00. Validation passed: **True**.

**19 source files verified**, 101,625,866 retained bytes (96.92 MiB). No new downloads were required for this validation.

| Cached asset | Actual count |
| --- | ---: |
| ports | 3,744 |
| marine | 126 |
| weather / wind | 126 |
| vessels | 60 |
| bathymetry | 21,901 |
| land | 8 |
| land world | 11 |
| coastline | 340 |
| boundaries | 48 |
| mpa | 0 |
| historical ais broadcast rows | 75,286 |
| historical AIS track points | 926 |
| historical demo cases | 3 |
| vessel identities | 11,037 |

The NOAA AIS archive records US coastal activity from 2024-01-01, explicitly shown as global demonstration context. The exact 926 displayed track points match source CSV latitude, longitude and timestamp. There is no verified historical AIS gap, SAR match, illegal fishing determination or Indian GFW case in this cache.

Marine and wind caches were refreshed directly from Open-Meteo on 2026-11-12 at 17:53 UTC. Each contains 126 regional locations and 240 hourly slots per location (30,240 location-hours), from 2026-11-12 00:00 through 2026-11-21 23:00 UTC. At refresh, marine fields were complete at 90 locations, partial at one, and missing at 35; all 126 wind locations had usable values. Null forecast slots remain null. Green Route interpolates nearby valid samples and excludes expired conditions. Run `python scripts/refresh_route_forecasts.py --forecast-days 10` before planning. Provider-returned units, source URLs, requested coordinates and download times are retained per sample; `.run/route-forecast-refresh.json` records the refresh. The validation timestamp and raw archive totals above describe the historical validation, not a new validation of all datasets.


## Provider state

| Provider dataset | State | Records |
| --- | --- | ---: |
| Natural Earth world ports | ready | 1,081 |
| Natural Earth 1:10 million land | ready | 8 |
| Open-Meteo Marine regional forecast grid | ready | 126 |
| NOAA ETOPO1 Indian Ocean 15 arc-minute subset | ready | 21,901 |
| Global Fishing Watch vessel identity | credentials_rejected | 0 |
| Open-Meteo coastal weather forecast | ready | 126 |
| Natural Earth 1:10 million coastline | ready | 340 |
| Copernicus Marine enhanced ocean data | credentials_required | 0 |
| Marine Regions eez | ready | 17 |
| Marine Regions territorial sea | ready | 15 |
| Marine Regions contiguous zone | ready | 15 |
| Marine Regions high seas | ready | 1 |
| World Database on Protected Areas marine polygons | manual_download_required | 0 |
| NGA World Port Index 2019 via NOAA digital atlas | ready | 3,630 |
| NOAA MarineCadastre actual AIS broadcast prefix sample, 2024-01-01 | ready | 75,286 |
| Global Fishing Watch fishing events | credentials_rejected | 0 |
| Global Fishing Watch encounters | credentials_rejected | 0 |
| Global Fishing Watch loitering | credentials_rejected | 0 |
| Global Fishing Watch port visits | credentials_rejected | 0 |
| Global Fishing Watch AIS gaps | credentials_rejected | 0 |
| Global Fishing Watch SAR detection report | credentials_rejected | 0 |
| Global Fishing Watch fishing activity report | credentials_rejected | 0 |

## Access that remains unavailable

- **Global Fishing Watch:** official identity and event probes rejected the supplied token with HTTP 401. Other GFW products remain blocked by that authentication failure; they were not obtained. Replace the token in `.env`, then run `python scripts/acquire_gfw.py`. The NOAA AIS archive survives an unsuccessful retry.
- **Protected Planet MPA polygons:** account/terms-controlled download required. Obtain India polygons from [Protected Planet](https://www.protectedplanet.net/country/IND) and place WGS84 GeoJSON at `data/raw/india_mpa.geojson`.
- **Direct Copernicus retrieval:** optional credentials and a dedicated download workflow are still required. The bootstrap does not implement direct extraction; Open-Meteo already provides Copernicus-derived forecasts.

The full source URLs, licensing, acquisition method, transformation parameters and precise recovery filenames are documented in [DATA_PROVENANCE.md](../DATA_PROVENANCE.md). Refresh commands preserve raw caches unless `--refresh` is explicitly used. `python scripts/preprocess_data.py` is offline and `python scripts/validate_data.py` verifies the retained data.
