# SAMUDRARAKSHAK AI
### Autonomous Maritime Intelligence & Ocean Operations Platform

[![Azure Deployment](https://img.shields.io/badge/Deployment-Microsoft%20Azure-0078D4?style=for-the-badge&logo=microsoftazure&logoColor=white)](https://samudra-backend.azurewebsites.net)
[![Build & Tests](https://img.shields.io/badge/Tests-39%2F39%20Passing-brightgreen?style=for-the-badge&logo=pytest&logoColor=white)](#automated-testing--validation)
[![Python](https://img.shields.io/badge/Backend-FastAPI%20%7C%20Python%203.12-3776AB?style=for-the-badge&logo=python&logoColor=white)](#the-unified-architecture)
[![Next.js](https://img.shields.io/badge/Frontend-Next.js%2015%20%7C%20React%2019-000000?style=for-the-badge&logo=nextdotjs&logoColor=white)](#the-unified-architecture)
[![Data Provenance](https://img.shields.io/badge/Data%20Source-Global%20Fishing%20Watch%20%7C%20NOAA-blue?style=for-the-badge&logo=databricks&logoColor=white)](#real-data-provenance)

> **Built for India's 7,516 km Coastline. Engineered for Global Ocean Operations.**
> 
> *From passive maritime monitoring to autonomous, auditable, evidence-based ocean action.*

---

## 🌐 Live Cloud Deployment

The complete application is deployed and operational on **Microsoft Azure (Central India)**:

| Service | Endpoint | Status |
| :--- | :--- | :--- |
| **Unified Web Platform** | [https://samudra-backend.azurewebsites.net](https://samudra-backend.azurewebsites.net) | **Production Live ✅** |
| **API Health & Bootstrap** | [https://samudra-backend.azurewebsites.net/api/bootstrap](https://samudra-backend.azurewebsites.net/api/bootstrap) | **HTTP 200 OK ✅** |
| **Real Vessel Fleet API (5,165 Ships)** | [https://samudra-backend.azurewebsites.net/api/vessels](https://samudra-backend.azurewebsites.net/api/vessels) | **Enriched & Ready ✅** |
| **Real-Time WebSocket Stream** | `wss://samudra-backend.azurewebsites.net/ws` | **Active Stream ✅** |
| **Interactive API Documentation** | [https://samudra-backend.azurewebsites.net/docs](https://samudra-backend.azurewebsites.net/docs) | **OpenAPI / Swagger ✅** |

---

## 🎯 Executive Overview

**SamudraRakshak AI** bridges the gap between massive ocean datasets and real-time operational maritime decisions. By unifying live satellite AIS feeds, Global Fishing Watch historical event records, ocean weather forecasting, and bathymetric terrain data into a single autonomous multi-agent coordination layer, the platform supports **fuel-aware voyage planning**.

1. **🌿 Green Shipping Route Optimization**: Weather-aware and ocean current-assisted route planning to reduce fuel consumption and CO₂ emissions.

---

## 🏗️ System Architecture

```mermaid
flowchart TD
  subgraph Data_Acquisition ["📡 Authoritative Maritime Ingestion"]
    AIS[AISStream Live Telemetry]
    GFW[Global Fishing Watch Fleet & Events]
    MET[Open-Meteo Currents, Wave and Wind Forecasts]
    BATH[GEBCO Bathymetry & Coastlines]
    NOAA[NOAA Historical AIS]
  end

  subgraph Core_Engine ["⚙️ Core Intelligence & Storage Layer"]
    DB[(SQLite WAL + Geospatial Vector Cache)]
    ORCH[Autonomous Mission Orchestrator]
    CATALOG[Auditable Data Catalog & Provenance Manager]
  end

  subgraph Multi_Agent_System ["🤖 5-Agent Collaborative Network"]
    direction TB
    A9[Green Route Planner] --> A12[Automated Reporter]
  end

  subgraph Operational_Surface ["🖥️ Unified Mission Command Surface"]
    MAP[Interactive Geospatial Ocean Map]
    TELEMETRY[Vessel Speed & Trajectory Profiles]
    CMD[⌘K Ocean Intelligence Command Bar]
    REPORTS[One-Click Printable PDF Mission Reports]
  end

  Data_Acquisition --> CATALOG --> DB
  DB --> ORCH
  ORCH --> Multi_Agent_System
  Multi_Agent_System --> Operational_Surface
```

---

## 🚀 Green Route

- **Problem**: Routes planned without adequate environmental information can miss opportunities to reduce fuel and CO2. Shipping carried about 2.89% of global anthropogenic CO2 emissions in 2018 ([Fourth IMO GHG Study](https://www.imo.org/en/ourwork/environment/pages/fourth-imo-greenhouse-gas-study-2020.aspx)); this is a dated global estimate, not project-measured impact.
- **Comparison** uses a direct AIS voyage, a recorded voyage with stops, or comparable recorded legs. Among qualifying paths in the first available group with the fewest stops, the single baseline is the one with the highest estimated fuel use. If all three groups are unavailable, the planner follows applicable lane segments and estimates the connecting sea passages using historical commercial traffic density. Both routes use the same departure, cruise speed, reference burn and voyage-time forecast model. [Data sources and method](docs/GREEN_ROUTE.md)
- **Environment**: Valid nearby current vectors, wave conditions and 10 m wind forecasts use a 100 km limit with route-area downloads (300 km for declared regional fallback). The planner requests additional forecasts at uncovered candidate positions and re-evaluates every retained path with the expanded snapshot. Evaluation splits at hourly forecast-selection and expiry boundaries. Positive savings require complete current/wave/wind inputs on both compared passages; missing conditions remain unknown.
- **Physics**: Along- and cross-current course keeping, illustrative wave resistance and apparent-wind added resistance. The default windage profile needs vessel calibration. Emissions use a declared HFO conversion factor.
- **Evidence**: Fuel/CO2 estimates, arrival trade-off, per-effect fuel breakdown, forecast coverage, candidate count and limitations are returned and saved. Small or zero savings are valid. A bounded candidate search is not a certified global optimum or navigational route; bathymetry/traffic/legal avoidance are not enforced.
- **Forecast updates**: The running backend refreshes ocean and wind forecasts every six hours, obtains closer samples around the requested passage, and retains labelled caches on outages. Both routes use one forecast snapshot and the same cruise speed. `ROUTE_FORECAST_AUTO_REFRESH=false` disables downloads; `python scripts/refresh_route_forecasts.py` remains available for manual refresh. See [Green Route methodology and validation](docs/GREEN_ROUTE.md).

## 📊 Real Data Provenance

SamudraRakshak AI strictly rejects fabricated data. Every displayed ship, coordinate, and boundary stems from authentic, peer-reviewed, or government-backed datasets:

| Dataset | Provider | Records in System | Role in Platform |
| :--- | :--- | :--- | :--- |
| **Vessel Fleet & Events** | Global Fishing Watch (GFW) | **5,165 Vessels** | Real fishing, encounter, loitering, and gap events |
| **Vessel Registry** | Global Fishing Watch | **12,287 Identities** | Flag state, ship dimensions, gear types |
| **Historical AIS** | NOAA Marine Cadastre | **6,000+ Track Points** | Historical vessel context in US waters |
| **Marine Weather & Currents**| Open-Meteo & Copernicus | **Hourly Forecasts** | Wave heights, surface wind, ocean currents |
| **Territorial Boundaries** | Marine Regions (Flanders) | **GeoJSON Features** | Sovereign EEZ and 12-nautical-mile territorial waters |
| **Marine Protected Areas** | Protected Planet (UNEP-WCMC)| **GeoJSON Polygons** | Sensitive ecological conservation areas |
| **Global Ports** | World Port Index / NGA | **3,700+ Ports** | Real origins, destinations, and pilot stations |
| **Bathymetry & Coastlines** | GEBCO / Natural Earth | **Global Contours** | Shallow-water navigational safety margins |

*Complete data lineage, acquisition scripts, licenses, and checksums are cataloged in [DATA_PROVENANCE.md](DATA_PROVENANCE.md).*

---

## 💻 Local Development & Quickstart

### Prerequisites
- **Python**: 3.11 or 3.12
- **Node.js**: 20.9+ (LTS)
- **Git**

### One-Command Launch

```bash
git clone https://github.com/Siddhanthkjain2005/SAMUDRARAKSHAK.git
cd SAMUDRARAKSHAK
./run.sh
```

This will automatically create a Python virtual environment, install dependencies, build the frontend, and launch both services:
- **Web UI**: [http://localhost:3000](http://localhost:3000)
- **API Docs**: [http://localhost:8000/docs](http://localhost:8000/docs)

### Manual Setup (Separate Terminals)

**Terminal 1 — Backend (FastAPI)**:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

**Terminal 2 — Frontend (Next.js)**:
```bash
cd frontend
npm install
npm run dev
```

---

## ⚙️ Environment Variables

Copy the template and configure your keys:

```bash
cp .env.example .env
```

| Variable | Description | Source |
| :--- | :--- | :--- |
| `GOOGLE_MAPS_API_KEY` | Google Maps JavaScript API with 3D capability | [Google Cloud Console](https://console.cloud.google.com/) |
| `GFW_API_ACCESS_TOKEN`| Bearer token for Global Fishing Watch Gateway v3 | [Global Fishing Watch Portal](https://globalfishingwatch.org/our-apis/) |
| `AISSTREAM_API_KEY` | Real-time WebSocket streaming key for live AIS | [AISStream.io](https://aisstream.io/) |
| `LLM_API_KEY` | Groq high-speed inference API key | [Groq Console](https://console.groq.com/) |
| `LLM_MODEL` | Authoritative reasoning model | `llama-3.3-70b-versatile` |
| `ENABLE_LIVE_AIS` | Toggle live streaming AIS connection | `true` or `false` |

---

## 🧪 Automated Testing & Validation

The codebase includes an automated test suite covering route calculations, API fallbacks, and data provenance:

```bash
# Run all unit and integration tests
pytest tests/ -v

# Run frontend TypeScript type checks
npm --prefix frontend run typecheck

# Validate dataset integrity and catalog manifests
python scripts/validate_data.py
```

**Test Suite Coverage**:
- `test_engines.py`: Route optimization heuristics, fuel consumption curves, geodesic distance equations, Hungarian fleet matching.
- `test_forecast_selection.py`: Spatial and temporal nearest-neighbor interpolation for marine forecast grids.
- `test_api_fallbacks.py`: Resilient offline dataset caching and graceful API provider degradation.
- `test_mission_and_provenance.py`: AIS timestamp integrity, saved routes, and route reports.

---

## ☁️ Production Deployment on Microsoft Azure

SamudraRakshak AI features a cloud-optimized architecture where the compiled Next.js client application is directly bundled and served by the high-concurrency FastAPI ASGI server:

- **Single Host Deployment**: Eliminates cross-origin CORS latency and simplifies SSL termination.
- **Port Binding**: Dynamic `0.0.0.0` binding adapted for Azure App Service routing via `WEBSITES_PORT=8000`.
- **WebSocket Streaming**: Native Azure WebSocket routing enabled on port 443 with adaptive client reconnection.
- **Persistent Caching**: Lightweight SQLite WAL database with fast zero-latency in-memory data catalog lookups.

To redeploy or update on Azure using the Azure CLI:

```bash
az webapp up \
  --name samudra-backend \
  --resource-group samudra-rg \
  --plan samudra-plan \
  --sku B1 \
  --runtime "PYTHON:3.12"
```

---

## 👥 Contributors & Hackathon Team

- **Siddhanth K Jain**
- **Adithya P**
- **Vishwas Y K**
- **Vikas Y K**

---

## 🌊 Data Attribution

Maritime datasets are credited to their respective open-access providers: Global Fishing Watch, NOAA, Flanders Marine Institute (Marine Regions), UNEP-WCMC, GEBCO, and Natural Earth.
