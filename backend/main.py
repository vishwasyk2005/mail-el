import asyncio
import json
import logging
import time
from contextlib import asynccontextmanager
from datetime import date
from fastapi import FastAPI,HTTPException,WebSocket,WebSocketDisconnect,Query,Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse,FileResponse
from fastapi.staticfiles import StaticFiles
from backend import config
from backend.schemas import RouteRequest,CommandRequest,VesselComparisonRequest
from backend.services import fuel_prices, storage
from backend.services.data_catalog import records,catalog,vessels as historical_vessels,read_json
from backend.services.geospatial import haversine
from backend.services.route_optimizer import compare_searches,optimize_route,RouteUnavailable
from backend.services.vessel_profiles import PROFILES
from backend.services.palk_passage import saved_crossing
from backend.services.route_requests import RouteRequests,RouteBusy
from backend.services.route_forecasts import RouteForecasts
from backend.services.fleet_impact import FleetImpact
from backend.services.fleet_calls import PortPairs
from backend.services.fleet_tracks import MAX_BYTES, import_positions
from backend.services.websocket_manager import manager
from backend.agents.orchestrator import Workflow,agent_states,STATE
from backend.agents.reporter import render_report
from backend.services.ais_time import parse_time
from backend.services.forecast_environment import select_forecast,utc_time
from backend.providers.aisstream import AISStreamProvider
from backend.providers.global_fishing_watch import GlobalFishingWatchProvider
from backend.providers.marine_weather import OpenMeteoProvider
from backend.providers.llm import GroqProvider

logger=logging.getLogger(__name__)
storage.initialize()
ais=AISStreamProvider(); gfw=GlobalFishingWatchProvider(); marine_provider=OpenMeteoProvider(); llm=GroqProvider()
background_tasks=set()
last_broadcast={}
route_requests=RouteRequests()
route_forecasts=RouteForecasts(enabled=config.ROUTE_FORECAST_AUTO_REFRESH)
fleet=FleetImpact()
port_pairs=PortPairs()

def track_task(coroutine):
    task=asyncio.create_task(coroutine);background_tasks.add(task);task.add_done_callback(background_tasks.discard);return task

async def on_ais(observation):
    mmsi=observation['mmsi'];stamp=time.monotonic()
    if stamp-last_broadcast.get(mmsi,0)>2:
        last_broadcast[mmsi]=stamp
        await manager.broadcast('ais',observation)
async def verify_providers():
    await asyncio.gather(gfw.search('MANGALORE',1),llm.explain('Report readiness in one sentence.',{'platform':'Route Optimizer','mode':'decision support','numerical_engines':'authoritative'}),return_exceptions=True)

async def update_fleet():
    # Record new arrivals even when nobody has the dashboard open.
    while True:
        await asyncio.sleep(60)
        try:
            await asyncio.to_thread(fleet.report, analyse=True)
        except Exception:
            logger.exception('Fleet update unavailable')
        await asyncio.sleep(3540)

@asynccontextmanager
async def lifespan(app):
    if config.COMMODITYSCOPE_API_KEY:
        track_task(fuel_prices.refresh_prices(config.COMMODITYSCOPE_API_KEY))
    if config.LIVE_ENABLED and config.AISSTREAM_API_KEY:track_task(ais.run(on_ais))
    track_task(verify_providers())
    track_task(route_forecasts.run())
    fleet.stop.clear()
    track_task(update_fleet())
    yield
    fleet.stop.set()
    route_forecasts.stop()
    for task in list(background_tasks):task.cancel()
    await asyncio.gather(*background_tasks,return_exceptions=True)

app=FastAPI(title='Route Optimizer',version='1.0.0',description='Unified maritime decision-support engine with auditable real-data provenance.',lifespan=lifespan)
app.add_middleware(CORSMiddleware,allow_origins=['*'],allow_methods=['*'],allow_headers=['*'])

def get_vessels():
    found={str(v['id']):v for v in historical_vessels()}
    now=storage.now(); current=parse_time(now)
    for v in storage.live_vessels():
        old=found.get(v['id'],{});timestamp=parse_time(v.get('timestamp'))
        is_recent=timestamp is not None and 0<=(current-timestamp).total_seconds()<600
        v={**old,**v,'events':old.get('events',[]),'provenance':'LIVE' if is_recent and ais.snapshot()['status']=='LIVE' else 'REAL DATA · OFFLINE CACHE'}
        found[v['id']]=v
    return list(found.values())

def current_marine_samples():
    return [select_forecast(sample) for sample in records('marine')]

def providers():
    hist=historical_vessels();marine=current_marine_samples();ports=records('ports')
    entries=catalog();entries=entries if isinstance(entries,list) else []
    boundary_count=sum(len(read_json(name,{}).get('features',[])) for name in ('boundaries.geojson','mpa.geojson') if isinstance(read_json(name,{}),dict))
    historical_ais=next((e for e in entries if e.get('id')=='historical_ais'),{})
    noaa_vessels=[v for v in hist if 'noaa' in str(v.get('source','')).lower()]
    gfw_vessels=records('gfw_identity') or [v for v in hist if 'global fishing watch' in str(v.get('source','')).lower() or str(v.get('source','')).lower()=='gfw']
    identities=records('vessel_identity') or hist
    identity_ids={str(v.get('mmsi') or v.get('id')) for v in identities+gfw_vessels}
    ais_state=ais.snapshot()
    marine_usable=sum(bool(m.get('environment_available')) for m in marine)
    marine_complete=sum(bool(m.get('complete_environment')) for m in marine)
    marine_status=('MODEL FORECAST' if marine_complete==len(marine) else 'PARTIAL MODEL FORECAST') if marine_usable else 'FORECAST EXPIRED / UNAVAILABLE'
    bathymetry=records('bathymetry');weather=records('weather')
    forecast_status=route_forecasts.status()
    items=[
        {'id':'google_maps','name':'Google Maps','status':'CONFIGURED' if config.GOOGLE_MAPS_API_KEY else 'MISSING KEY','records':None,'provenance':'MAP PROVIDER','detail':'Browser map availability is verified by the map component.'},
        {'id':'aisstream','name':'AISStream',**ais_state,'records':storage.ais_count(),'provenance':'LIVE' if ais_state['status']=='LIVE' else 'OFFLINE CACHE'},
        {'id':'gfw','name':'Global Fishing Watch',**gfw.state,'records':len(gfw_vessels),'provenance':'HISTORICAL'},
        {'id':'noaa_ais','name':'NOAA Historical AIS','status':'OFFLINE REAL DATASET' if noaa_vessels else 'UNAVAILABLE',
            'records':int(historical_ais.get('records',0)) if noaa_vessels else 0,'provenance':'HISTORICAL REAL DATA',
            'track_vessels':len(noaa_vessels),'track_observations':sum(len(v.get('track',[])) for v in noaa_vessels),
            'detail':'US coastal AIS archive; global demonstration context, not Indian vessel positions. Raw observations and the track subset are counted separately.',
            'last_refresh':historical_ais.get('date_downloaded')},
        {'id':'vessel_identity','name':'Vessel Identity Cache','status':'LOCAL CACHE' if identity_ids else 'UNAVAILABLE','records':len(identity_ids),
            'provenance':'HISTORICAL REAL DATA','detail':'Distinct cached vessel identities with their original source provider; only a curated subset has track points.'},
        {'id':'marine','name':'Open-Meteo Marine','status':marine_status if marine else 'UNAVAILABLE','records':len(marine),
            'provenance':'MODEL FORECAST','detail':f'{marine_usable}/{len(marine)} regional samples contain conditions valid for current UTC; {marine_complete} include both currents and waves. Forecast downloads: {forecast_status["status"].lower()}. Automatic updates {"enabled (six-hour refresh)" if forecast_status["automatic_refresh"] else "disabled"}. Numerical forecasts, not sensor measurements.',
            'usable_samples':marine_usable,'complete_samples':marine_complete,'last_refresh':forecast_status['oldest_download_at'],
            'forecast_updates':forecast_status},
        {'id':'ports','name':'World Ports','status':'LOCAL CACHE' if ports else 'UNAVAILABLE','records':len(ports),'provenance':'REAL DATA','detail':'Downloaded real port coordinates and identities.'},
        {'id':'boundaries','name':'Marine Boundaries','status':'LOCAL CACHE' if boundary_count else 'UNAVAILABLE','records':boundary_count,'provenance':'REAL DATA','detail':'Downloaded polygons; boundary legal interpretation requires verification.'},
        {'id':'bathymetry','name':'NOAA ETOPO Bathymetry','status':'LOCAL CACHE' if bathymetry else 'UNAVAILABLE','records':len(bathymetry),'provenance':'REAL DATA','detail':'Subsampled global relief data for ocean context; not under-keel clearance or navigation.'},
        {'id':'weather','name':'Open-Meteo Coastal Weather','status':'MODEL FORECAST' if weather else 'UNAVAILABLE','records':len(weather),'provenance':'MODEL FORECAST','detail':'Cached coastal atmosphere model forecasts.'},
        {'id':'llm','name':'Groq Intelligence',**llm.state,'records':None,'provenance':'AI EXPLANATION'},
        {'id':'database','name':'Mission / AIS Store','status':'SQLITE READY','records':storage.ais_count(),'provenance':'LOCAL PERSISTENCE','detail':'SQLite WAL durable fallback. Optional PostGIS is provided by Docker Compose.'},
    ]
    return items

def route_scenarios(ports):
    aliases=[('mangaluru','kochi','Mangaluru → Kochi'),('mumbai','mangaluru','Mumbai → Mangaluru')]
    ids={p['id'] for p in ports}
    return [{'origin_id':a,'destination_id':b,'name':n} for a,b,n in aliases if a in ids and b in ids]

@app.get('/api/health')
def health():return {'status':'ok','service':'samudrarakshak','database':'sqlite','timestamp':storage.now()}

@app.get('/api/config')
def public_config():return {'google_maps_key':config.GOOGLE_MAPS_API_KEY}

@app.get('/api/bootstrap')
def bootstrap():
    v=get_vessels();p=records('ports')
    return {'providers':providers(),'fuel_prices':fuel_prices.current_prices(),'stats':{'ports':len(p),
        **storage.impact_summary(),'recorded_ais_observations':storage.ais_count()},
        'ports':p,'vessels':v[:1000],'marine':current_marine_samples(),'agents':agent_states(),
        'vessel_profiles':[profile.describe() for profile in PROFILES.values()],
        'scenarios':{'routes':route_scenarios(p)},
        'recent_missions':storage.mission_summaries(10)['missions'],
        'notice':'Route estimates require human review.'}

@app.get('/api/providers')
def provider_status():return providers()

@app.get('/api/routes/forecast-status')
def route_forecast_status():return route_forecasts.status()

def fleet_report(day, analyse):
    try:
        return fleet.report(day, analyse=analyse)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

@app.get('/api/fleet/impact')
def daily_fleet(day:date | None=None):
    return fleet_report(day, False)

@app.post('/api/fleet/analyse')
def analyse_fleet(day:date | None=None):
    return fleet_report(day, True)

@app.get('/api/fleet/port-pairs')
def port_pair_estimates():
    return port_pairs.report()

@app.post('/api/fleet/port-pairs')
def refresh_port_pairs(request:Request):
    origin = request.headers.get('origin')
    if origin and origin.rstrip('/') != str(request.base_url).rstrip('/'):
        raise HTTPException(403, 'Refresh port calls from the project website.')
    port_pairs.start()
    return port_pairs.report()

@app.post('/api/fleet/import')
async def import_fleet(request:Request, source:str=Query(min_length=3,max_length=90)):
    # A same-origin local upload can only add positions to the fleet archive.
    # No paths, URLs or client-calculated savings are accepted.
    origin = request.headers.get('origin')
    if origin and origin.rstrip('/') != str(request.base_url).rstrip('/'):
        raise HTTPException(403, 'Import positions from the project website.')
    if request.headers.get('content-type','').split(';')[0].lower() != 'text/csv':
        raise HTTPException(415,'Upload a CSV of historical positions.')
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw)+len(chunk)>MAX_BYTES:
            raise HTTPException(413,'Choose a CSV up to 20 MB.')
        raw.extend(chunk)
    try:
        return await asyncio.to_thread(import_positions,raw,source)
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from exc

@app.get('/api/agents')
def agents():return agent_states()

@app.get('/api/ports')
def port_search(q:str='',limit:int=Query(40,ge=1,le=2000)):
    return [p for p in records('ports') if q.lower() in (p.get('name','')+' '+p.get('country','')).lower()][:limit]

@app.get('/api/vessels')
def vessel_list():return get_vessels()

@app.get('/api/vessels/{identifier}')
def vessel_details(identifier:str):
    vessel=next((v for v in get_vessels() if v['id']==identifier or str(v.get('mmsi'))==identifier),None)
    if vessel is None:raise HTTPException(404,'No recorded vessel with this identifier.')
    track=storage.ais_observations(200,vessel.get('mmsi',identifier)) or vessel.get('track',[])
    return {**vessel,'track':track}

@app.get('/api/map/land')
def land_geojson():return read_json('land.geojson',{'type':'FeatureCollection','features':[]})

@app.get('/api/map/land_world')
def world_land_geojson():return read_json('land_world.geojson',{'type':'FeatureCollection','features':[]})

@app.get('/api/map/boundaries')
def boundary_geojson():
    features=[]
    for name in ('boundaries.geojson','mpa.geojson'):
        data=read_json(name,{})
        if isinstance(data,dict):features.extend(data.get('features',[]))
    return {'type':'FeatureCollection','features':features}

@app.get('/api/map/mpa')
def mpa_geojson():return read_json('mpa.geojson',{'type':'FeatureCollection','features':[]})

@app.get('/api/data/catalog')
def data_catalog():return catalog()

@app.get('/api/data/{dataset}')
def data_preview(dataset:str,limit:int=Query(20,ge=1,le=500),offset:int=Query(0,ge=0)):
    allowed={'ports','vessels','vessel_identity','gfw_identity','marine','bathymetry','weather'}
    if dataset not in allowed:raise HTTPException(404,'Unknown preview dataset.')
    rows=records(dataset)
    return {'dataset':dataset,'count':len(rows),'offset':offset,'rows':rows[offset:offset+limit]}

async def persist_and_publish(mission):
    await asyncio.to_thread(storage.save_mission,mission)
    for entry in mission.get('trace',[]):await manager.broadcast('agent_trace',entry)
    await manager.broadcast('mission',{'id':mission['id'],'type':mission['type'],'created_at':mission.get('created_at')})
    return mission

def route_ports(request):
    ports=records('ports');origin=next((p for p in ports if str(p['id'])==request.origin_id),None);destination=next((p for p in ports if str(p['id'])==request.destination_id),None)
    if not origin or not destination:raise HTTPException(422,'Origin or destination port is not present in the real port cache.')
    return origin,destination

def route_workflow(request):
    origin,destination=route_ports(request)
    workflow=Workflow('route','NEW_SHIPPING_MISSION')
    snapshot=route_forecasts.snapshot()
    marine=snapshot['marine'];weather=snapshot['weather']
    workflow.timed_record('environment','Loaded current, wave and wind forecasts for voyage-time evaluation.',lambda:{'marine_samples':len(marine),'wind_samples':len(weather),'provenance':'MODEL FORECAST'})
    try:
        result=workflow.run('green_route','Compared baseline and optimal candidates at equal cruise speed using route-area forecasts and several arrival-time alternatives.',
            optimize_route,origin,destination,marine,request.speed_knots,request.reference_fuel_tpd,request.safety_buffer_km,
            planned_at=request.planned_at,weather=weather,forecast_loader=route_forecasts.for_corridor,
            forecast_enricher=route_forecasts.fill_gaps,recorded_forecast_loader=route_forecasts.for_recorded_paths,
            departure_window_hours=request.departure_window_hours,waiting_fuel_tpd=request.waiting_fuel_tpd,
            vessel_profile_id=request.vessel_profile_id)
    except RouteUnavailable as exc:raise HTTPException(422,str(exc)) from exc
    workflow.timed_record('skeptic','Recorded forecast coverage, equal-speed comparison and uncalibrated model limitations.',lambda:{'land_intersections':result['optimized']['land_intersections'],'navigational_certification':False,'same_speed':result['baseline']['speed_knots']==result['optimized']['speed_knots'],'evidence':result['evidence'],'savings_derived_from_engine':True})
    return workflow.finish(result)


def compare_vessels(request):
    """Run independent searches against one shared departure and forecast field.

    This preview must not replace a saved passage in the mission impact totals.
    The first search loads the corridor (or all eligible AIS tracks) and may
    repair coverage. Freeze that final snapshot for the remaining searches.
    """
    origin, destination = route_ports(request)
    departure = utc_time(request.planned_at)
    regional = route_forecasts.snapshot()
    shared = None

    def corridor(coordinates, land):
        nonlocal shared
        if shared is None:
            shared = route_forecasts.for_corridor(coordinates, land)
        return shared

    def recorded(paths, land):
        nonlocal shared
        if shared is None:
            shared = route_forecasts.for_recorded_paths(paths, land)
        return shared

    def repair(*args, **kwargs):
        nonlocal shared
        shared = route_forecasts.fill_gaps(*args, **kwargs)
        return shared

    searches = []
    for profile in PROFILES.values():
        try:
            search = optimize_route(
                origin, destination, regional['marine'], request.speed_knots,
                profile.reference_tpd, request.safety_buffer_km, planned_at=departure,
                weather=regional['weather'], vessel_profile_id=profile.id,
                forecast_loader=corridor, recorded_forecast_loader=recorded,
                forecast_enricher=repair if not searches else None, defer_comparison=True)
        except RouteUnavailable as exc:
            raise HTTPException(422, f'{profile.ship_type.title()} · {exc}') from exc
        searches.append(search)
    return {'routes': compare_searches(searches)}


@app.post('/api/routes/compare-vessels')
async def compare_vessels_endpoint(request: VesselComparisonRequest):
    try:
        return await route_requests.run(
            ('compare-vessels', request.model_dump_json()),
            lambda: asyncio.to_thread(compare_vessels, request))
    except RouteBusy as exc:
        raise HTTPException(429, str(exc), headers={'Retry-After':'10'}) from exc

@app.post('/api/routes/optimize')
async def route_endpoint(request:RouteRequest):
    async def calculate_and_save():
        return await persist_and_publish(await asyncio.to_thread(route_workflow,request))
    try:
        return await route_requests.run(request.model_dump_json(),calculate_and_save)
    except RouteBusy as exc:
        raise HTTPException(429,str(exc),headers={'Retry-After':'10'}) from exc

@app.get('/api/missions')
def missions_endpoint(limit:int=Query(30,ge=1,le=100),offset:int=Query(0,ge=0),type:str|None=None):
    if type is not None and type != 'route':raise HTTPException(422,'Unknown mission type.')
    return storage.mission_summaries(limit,offset,type)

@app.get('/api/missions/{identifier}')
def mission_endpoint(identifier:str):
    result=storage.mission_by_id(identifier)
    if result is None:raise HTTPException(404,'Mission not found.')
    if saved_crossing(result):
        result['passage_recalculation_reason'] = "This saved route crossed the shallow passage at Pamban or Adam's Bridge. Recalculate it before using its distance or fuel estimate."
    if isinstance(result.get('trace'), list):
        result['trace'] = [entry for entry in result['trace'] if entry.get('agent') in STATE]
    if isinstance(result.get('execution_scope'), list):
        result['execution_scope'] = [agent for agent in result['execution_scope'] if agent in STATE]
    return result

@app.get('/api/reports/{identifier}',response_class=HTMLResponse)
def report_endpoint(identifier:str):return render_report(mission_endpoint(identifier))

@app.post('/api/command')
async def command_endpoint(request:CommandRequest):
    message=request.message.lower()
    if not any(word in message for word in ('optimize','optimise','route','shipping')):
        return {'message':'Choose a departure and arrival port to optimize a passage in Green Route.',
                'action':'overview','mission':None,'source':'DETERMINISTIC COMMAND ROUTER'}
    ports=records('ports');mentioned=[]
    aliases={'mangalore':'mangaluru','cochin':'kochi','bombay':'mumbai'}
    for old,new in aliases.items():message=message.replace(old,new)
    for p in ports:
        names=[str(p.get('id','')).lower(),str(p.get('name','')).lower()]
        if any(len(name)>3 and name in message for name in names):mentioned.append(p)
    mentioned.sort(key=lambda p:min([message.find(n) for n in [str(p['id']).lower(),p['name'].lower()] if n in message] or [9999]))
    if len(mentioned)<2:
        return {'message':'Choose an origin and destination in Green Route, or name two cached ports, for example “Optimize Mangaluru to Kochi.”','action':'route','source':'DETERMINISTIC COMMAND ROUTER'}
    mission=await route_endpoint(RouteRequest(origin_id=mentioned[0]['id'],destination_id=mentioned[1]['id']))
    context={key:mission.get(key) for key in ('savings','summary','explanation','assumptions')}
    context['mission_type']='route'
    fallback=mission.get('explanation','Route calculation completed.')
    explanation=await llm.explain(request.message,context)
    return {'message':explanation or fallback,'action':'route','mission':mission,'source':'GROQ · VERIFIED ENGINE CONTEXT' if explanation else 'DETERMINISTIC ENGINE EXPLANATION'}

@app.websocket('/ws')
async def websocket_endpoint(websocket:WebSocket):
    await manager.connect(websocket)
    try:
        await websocket.send_json({'type':'connected','data':{'timestamp':storage.now(),'provenance':'Events retain their original source timestamp.'}})
        while True:
            message=await websocket.receive_text()
            if message=='ping':await websocket.send_json({'type':'pong','data':{'timestamp':storage.now()}})
    except (WebSocketDisconnect,RuntimeError):manager.disconnect(websocket)

STATIC_DIR = config.ROOT / 'frontend' / 'out'
if STATIC_DIR.exists():
    _next_dir = STATIC_DIR / '_next'
    if _next_dir.exists():
        app.mount('/_next', StaticFiles(directory=str(_next_dir)), name='next-static')

    @app.get('/{full_path:path}')
    async def serve_frontend(full_path: str):
        if full_path.startswith('api/'):
            raise HTTPException(404,'Unknown API endpoint.')
        file_path = STATIC_DIR / full_path
        if file_path.is_file():
            return FileResponse(str(file_path))
        index_file = STATIC_DIR / 'index.html'
        if index_file.is_file():
            return FileResponse(str(index_file))
        return FileResponse(str(STATIC_DIR / '404.html'))
