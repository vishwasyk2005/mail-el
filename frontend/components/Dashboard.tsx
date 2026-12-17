'use client';
import {useState,useEffect,useCallback,useRef,useMemo} from 'react';
import {AnimatePresence,motion} from 'framer-motion';
import {ArrowUpDown,Clock3,Maximize2,Minimize2,Navigation,Route as RouteIcon,Anchor,ArrowDown,ArrowRight,ArrowUpRight,BookOpen,Check,ChevronDown,ChevronRight,CircleHelp,Compass,Database,Download,Eye,Flag,Globe2,Layers,Leaf,Loader2,Network,Pause,Play,Radio,RefreshCw,Search,ShieldCheck,Ship,Sparkles,TriangleAlert,Waves,Wind,X} from 'lucide-react';
import OceanMap from './OceanMap';
import FleetImpact from './FleetImpact';
import MoneySaved,{PriceContext} from './MoneySaved';
import {routeFuelMix} from '../lib/fuel-prices';
import {isLightMode,saveTheme,themeKey} from '../lib/theme';
import VesselComparison from './VesselComparison';
import {evidencePreview,vesselLabel,vesselLines,type ComparisonView} from '../lib/vessel-comparison';
import DepartureWindow from './DepartureWindow';
import RouteEnvironmentComparison from './RouteEnvironmentComparison';
import {routeComparisonComplete} from '../lib/route-evidence';
import {api,Bootstrap,emptyBootstrap,isIndianPort,Mission,num,Trace,Vessel,mergeTraces,sourceTimeLabel} from '../lib/types';
import OceanHeader, {currentView,NAV} from './OceanHeader';
import OceanArt,{type Scene} from './OceanArt';
const DEMO=[{title:'One ocean. One intelligence layer.',subtitle:'A unified operational picture of India’s western coast.',mission:'control'},{title:'A more efficient way forward.',subtitle:'Agents evaluate maritime paths against ocean currents and wave exposure.',mission:'route'},{title:'Intelligence you can trace.',subtitle:'Every recommendation connects to data, assumptions, and uncertainty.',mission:'agents'},{title:'Voyage impact',subtitle:'Estimated fuel and carbon savings.',mission:'impact'}] as const;
const SUPPORTED_AGENTS=new Set(['orchestrator','green_route','environment','skeptic','report']);
const SUPPORTED_PROVIDERS=new Set(['google_maps','aisstream','gfw','historical_ais','noaa_ais','vessel_identity','marine','ports','boundaries','bathymetry','weather','llm','database']);
const SUPPORTED_DATASETS=new Set(['ports','land','marine','bathymetry','gfw_identity','weather','coastline','copernicus','eez','territorial_sea','contiguous_zone','high_seas','mpa','nga_ports','historical_ais','gfw_fishing','gfw_encounter','gfw_loitering','gfw_port_visit','gfw_gap','gfw_sar','gfw_fishing_effort']);
const isVisibleMission=(mission:any)=>mission?.type==='route';
const isVisibleTrace=(entry:Trace)=>SUPPORTED_AGENTS.has(entry.agent)&&(!entry.output?.mission_type||entry.output.mission_type==='route')&&(!entry.output?.mission_id||/^route-/.test(entry.output.mission_id));
const visibleMission=(mission:any)=>({...mission,trace:(mission.trace||[]).filter(isVisibleTrace),...(Array.isArray(mission.execution_scope)?{execution_scope:mission.execution_scope.filter((id:string)=>SUPPORTED_AGENTS.has(id))}:{})});
function visibleBootstrap(raw:any):Bootstrap{
 const stats=Object.fromEntries(Object.entries(raw.stats||{}).filter(([key])=>['ports','fuel_saved_t','mdo_saved_t','mgo_saved_t','co2_avoided_t','recorded_ais_observations','unique_route_scenarios','unsupported_route_scenarios'].includes(key))) as Record<string,number>;
 return {...emptyBootstrap,providers:(raw.providers||[]).filter((p:any)=>SUPPORTED_PROVIDERS.has(p.id)),stats,
  fuel_prices:raw.fuel_prices,ports:raw.ports||[],vessels:raw.vessels||[],marine:raw.marine||[],vessel_profiles:raw.vessel_profiles||[],
  agents:(raw.agents||[]).filter((a:any)=>SUPPORTED_AGENTS.has(a.id)).map((a:any)=>{
   const output=a.last_output;const unsupported=output?.mission_id&&!/^route-/.test(output.mission_id)||output?.mission_type&&output.mission_type!=='route';
   return unsupported?{...a,status:'IDLE',last_output:null,execution_ms:null}:a;
  }),scenarios:raw.scenarios||emptyBootstrap.scenarios};
}

function Badge({children,tone='teal'}:{children:React.ReactNode;tone?:string}){return <span className={`badge ${tone}`}><i/>{children}</span>}
function Reading({label,value,unit}:{label:string;value:string;unit:string}){
 return <div><span>{label}</span><b>{value} <small>{unit}</small></b></div>
}
function Metric({label,value,unit,note,scene,action}:{label:string;value:string;unit?:string;note:string;scene:Scene;action:()=>void}){
 return <button className="ocean-stat" data-scene={scene} onClick={action}>
  <span>{label}<ArrowUpRight size={13}/></span><strong>{value} <small>{unit}</small></strong><p>{note}</p>
  <OceanArt scene={scene}/>
 </button>
}
function sourceTone(status:string){
 if(/error|failed|unavailable|missing|manual|partial|fallback|disconnected/i.test(status))return 'amber';
 return /^(LIVE|CONNECTED|READY|SQLITE READY)$/i.test(status)?'teal':'muted';
}
function Empty({title,detail}:{title:string;detail:string}){return <div className="empty"><Radio size={25}/><b>{title}</b><p>{detail}</p></div>}
export default function Dashboard(){
 const [lightMode,setLightMode]=useState(isLightMode);
 const toggleTheme=()=>{saveTheme(!lightMode);setLightMode(!lightMode)};
 useEffect(()=>{
  const sync=(event:StorageEvent)=>{
   if(event.key!==themeKey&&event.key!==null)return;
   const light=event.newValue==='light';
   document.documentElement.dataset.theme=light?'light':'dark';
   setLightMode(light);
  };
  window.addEventListener('storage',sync);
  return ()=>window.removeEventListener('storage',sync);
 },[]);
 const [data,setData]=useState<Bootstrap>(emptyBootstrap),[view,setView]=useState<Mission>(currentView),[key,setKey]=useState(''),[loading,setLoading]=useState(true),[error,setError]=useState(''),[busy,setBusy]=useState(''),[route,setRoute]=useState<any>(null),[trace,setTrace]=useState<Trace[]>([]),[selected,setSelected]=useState<Vessel|null>(null),[focus,setFocus]=useState<any>(null),[origin,setOrigin]=useState(''),[destination,setDestination]=useState(''),[customSpeed,setSpeed]=useState(12),[customFuel,setFuel]=useState(20),[plannedAt,setPlannedAt]=useState(''),[layers,setLayers]=useState({vessels:true,ports:true,currents:true,routes:true,boundaries:true,grid:true}),[commandOpen,setCommandOpen]=useState(false),[command,setCommand]=useState(''),[answer,setAnswer]=useState(''),[detail,setDetail]=useState<any>(null),[catalog,setCatalog]=useState<any[]>([]),[datasetQuery,setDatasetQuery]=useState(''),[demo,setDemo]=useState(false),[demoStep,setDemoStep]=useState(0),[paused,setPaused]=useState(false),[clock,setClock]=useState(''),[wsState,setWsState]=useState('CONNECTING');
 const [expanded,setExpanded]=useState(false);
 const [center,setCenter]=useState({latitude:14.35,longitude:72.8});
 const [issuesOnly,setIssuesOnly]=useState(false);
 const [library,setLibrary]=useState<'sources'|'datasets'>('sources');
 const [panel,setPanel]=useState<'map'|'sources'>('map');
 const [editPlan,setEditPlan]=useState(true);
 const enterView=(v:Mission)=>{
   setExpanded(false);setView(v);setCommandOpen(false);setDetail(null);
   window.scrollTo(0,0);
 };
 useEffect(()=>{
   const back=()=>{setDemo(false);enterView(currentView())};
   window.addEventListener('popstate',back);
   return ()=>window.removeEventListener('popstate',back);
 },[]);
 useEffect(()=>{
   if(!expanded)return;
   const saved=document.body.style.overflow;
   document.body.style.overflow='hidden';
   return ()=>{document.body.style.overflow=saved};
 },[expanded]);
 const [profileId,setProfileId]=useState('');
 const [compared,setCompared]=useState<any[]>([]);
 const [comparisonView,setComparisonView]=useState<ComparisonView>('spaced');
 const [showBaseline,setShowBaseline]=useState(false);
 const compareAll=profileId==='all';
 const profile=data.vessel_profiles?.find(p=>p.id===profileId);
 const speed=compareAll?12:profile?.speed_knots??customSpeed;
 const fuel=profile?.reference_tpd??customFuel;
 const [demoMinutes,setDemoMinutes]=useState(3);
 const [windowChoice,setWindowChoice]=useState<number|null>(null);
 const [waitingBurn,setWaitingBurn]=useState('');
 const windowHours=compareAll?0:windowChoice??(destination==='port-blair-1730088743'?72:0);
 const fillDeparture=(utc:string)=>{
   const time=new Date(utc);
   setPlannedAt(new Date(time.getTime()-time.getTimezoneOffset()*60000).toISOString().slice(0,16));
   setOrigin(route.origin.id);setDestination(route.destination.id);
   setProfileId(route.fuel_model?.vessel_profile?.id??'');
   if(!route.fuel_model?.vessel_profile){setSpeed(route.baseline.speed_knots);setFuel(route.fuel_model.reference_burn_tpd);}
   setWindowChoice(0);
 };
 const [showGreenRouteVessels,setShowGreenRouteVessels]=useState(false);
 const mapRef=useRef<any>(null), initialized=useRef(false),demoActions=useRef(new Set<number>()),streamMissionVisible=useRef(true);
 const checkedRoute=route?.port_access?.version===1&&!route.passage_recalculation_reason?route:null;
 const showingGroup=view==='route'&&!!checkedRoute&&compared.includes(checkedRoute);
 const mapRoute=useMemo(()=>showingGroup?{
   port_access:checkedRoute.port_access,
   baseline:showBaseline?checkedRoute.baseline:undefined,
   spaceVessels:comparisonView==='spaced',
   vesselLines:vesselLines(compared,checkedRoute,comparisonView==='single')
 }:checkedRoute,[showingGroup,checkedRoute,showBaseline,compared,comparisonView]);

 const [refreshError,setRefreshError]=useState('');
 const refreshing=useRef(false);
 const refresh=useCallback(async()=>{
  if(refreshing.current)return;
  refreshing.current=true;
  try{
   const d=visibleBootstrap(await api('bootstrap'));
   setData(d);setRefreshError('');
   if(!initialized.current&&d.ports.length){
    const scenario=d.scenarios?.routes?.[0];
    setOrigin(scenario?.origin_id||d.ports[0].id);
    setDestination(scenario?.destination_id||d.ports[1]?.id||d.ports[0].id);
    initialized.current=true;
   }
  }catch(e:any){
   setRefreshError(initialized.current?'Dashboard refresh delayed. Showing the previous data until the next update.':'Dashboard data could not load. '+e.message);
  }finally{
   refreshing.current=false;setLoading(false);
  }
 },[]);
 // A long calculation already refreshes the dashboard on completion.
 useEffect(()=>{
  if(busy)return;
  const timer=setInterval(refresh,20000);
  return ()=>clearInterval(timer);
 },[busy,refresh]);
 useEffect(()=>{refresh();api('config').then(c=>setKey(c.google_maps_key||c.googleMapsKey||'')).catch(()=>{});api('data/catalog').then(c=>setCatalog((Array.isArray(c)?c:c.datasets||c.catalog||[]).filter((entry:any)=>SUPPORTED_DATASETS.has(entry.id)))).catch(()=>{});const c=setInterval(()=>setClock(new Date().toLocaleTimeString('en-IN',{timeZone:'Asia/Kolkata'})+' IST'),1000);return()=>{clearInterval(c)}},[refresh]);
 useEffect(()=>{let ws:WebSocket;let timer:ReturnType<typeof setTimeout>;let stopped=false;function connect(){const protocol=window.location.protocol==='https:'?'wss':'ws';const wsPort=window.location.port==='3000'?':8000':(window.location.port?`:${window.location.port}`:'');const endpoint=process.env.NEXT_PUBLIC_WS_URL||`${protocol}://${window.location.hostname}${wsPort}/ws`;ws=new WebSocket(endpoint);ws.onopen=()=>setWsState('CONNECTED');ws.onmessage=(e)=>{try{const m=JSON.parse(e.data);if(m.type==='agent_trace'){if(m.data.agent==='orchestrator'&&m.data.output?.mission_id)streamMissionVisible.current=/^route-/.test(m.data.output.mission_id);if(streamMissionVisible.current&&isVisibleTrace(m.data))setTrace(t=>mergeTraces(t,[m.data]));}if(m.type==='ais'&&!m.data.replay){setData(d=>{const old=d.vessels.find(v=>v.id===m.data.id||v.mmsi===m.data.mmsi);return {...d,vessels:[{...old,...m.data},...d.vessels.filter(v=>v.id!==m.data.id&&v.mmsi!==m.data.mmsi)].slice(0,1000)}})}}catch{}};ws.onerror=()=>setWsState('RECONNECTING');ws.onclose=()=>{setWsState('OFFLINE');if(!stopped)timer=setTimeout(connect,8000)}}connect();return()=>{stopped=true;clearTimeout(timer);ws?.close()}},[]);
 const remember=(result:any)=>{if(!isVisibleMission(result))return;if(result.trace)setTrace(t=>mergeTraces(t,result.trace.filter(isVisibleTrace)));};
 const run=async(name:string,fn:()=>Promise<any>,setter:(x:any)=>void)=>{setBusy(name);setError('');try{const result=visibleMission(await fn());setter(result);remember(result);refresh();return result}catch(e:any){setError(e.message)}finally{setBusy('')}};
 const chooseVessel=(v:Vessel)=>{setSelected(v);setFocus({...v,zoom:8,id:`v-${v.id}`});};
 const optimize=()=>{
   const departure=plannedAt?new Date(plannedAt):null;
   if(departure&&!Number.isFinite(departure.getTime())){setError('Choose a valid departure time.');return;}
   if(compareAll){
    return run('Comparing vessel profiles at 12 kn',()=>api('routes/compare-vessels',{
     origin_id:origin,destination_id:destination,speed_knots:12,...(departure?{planned_at:departure.toISOString()}:{})
    }),result=>{
     if(result.routes?.length!==3)throw new Error('The vessel comparison is incomplete. Please retry.');
     setCompared(result.routes);setRoute(result.routes[0]);setComparisonView('spaced');setShowBaseline(false);
    });
   }
   if(windowHours&&waitingBurn!==''&&(!Number.isFinite(+waitingBurn)||+waitingBurn<0||+waitingBurn>500)){
    setError('Waiting fuel must be between 0 and 500 tonnes per day.');return;
   }
   if(profileId&&!profile){setError('Select an available vessel profile.');return;}
   return run('Evaluating ocean routes',()=>api('routes/optimize',{origin_id:origin,destination_id:destination,speed_knots:speed,
    ...(profile?{vessel_profile_id:profile.id}:{reference_fuel_tpd:fuel}),
    departure_window_hours:windowHours,waiting_fuel_tpd:windowHours&&waitingBurn!==''?+waitingBurn:null,...(departure?{planned_at:departure.toISOString()}:{})}),result=>{setCompared([]);setRoute(result)});
 };
 const submitCommand=async(text=command)=>{
   if(!text.trim())return;
   const match=NAV.find(n=>[n.name,n.short].some(label=>label.toLowerCase()===text.trim().toLowerCase()));
   if(match){go(match.id);return;}
   setCommand(text);
   if(!/(optimi[sz]e|route|shipping)/i.test(text)){
     setAnswer('Choose a departure and arrival port to optimize a passage in Green Route.');return;
   }
   setBusy('Interpreting command');
   try{
     const result=await api('command',{message:text.replace(/optimise/gi,'optimize')});
     if(result.mission&&!isVisibleMission(result.mission)){setAnswer('Green Route is available for passage optimization.');return;}
     const mission=result.mission?visibleMission(result.mission):null;
     if(!mission&&result.action!=='route'){setAnswer('Choose a departure and arrival port to optimize a passage in Green Route.');return;}
     setAnswer(typeof result.message==='string'?result.message:JSON.stringify(result.message||result.explanation||result));
     if(mission?.type==='route'){setCompared([]);setRoute(mission);go('route')}
     if(mission){remember(mission);refresh()}
   }catch(e:any){setAnswer(e.message)}finally{setBusy('')}
 };
 useEffect(()=>{const listener=(e:KeyboardEvent)=>{if((e.metaKey||e.ctrlKey)&&e.key==='k'){e.preventDefault();setCommandOpen(o=>!o)}if(e.key==='Escape'){setExpanded(false);setDemo(false);setCommandOpen(false);setDetail(null)}if(!demo||['INPUT','SELECT','TEXTAREA'].includes((e.target as HTMLElement).tagName))return;if(e.code==='Space'){e.preventDefault();setPaused(p=>!p)}if(e.key==='ArrowRight')setDemoStep(s=>Math.min(s+1,DEMO.length-1));if(e.key==='ArrowLeft')setDemoStep(s=>Math.max(s-1,0));if(e.key.toLowerCase()==='r'){demoActions.current.clear();setDemoStep(0)}};window.addEventListener('keydown',listener);return()=>window.removeEventListener('keydown',listener)},[demo]);
 useEffect(()=>{if(!demo||paused||busy||loading)return;const t=setTimeout(()=>{if(demoStep<DEMO.length-1)setDemoStep(demoStep+1);else setPaused(true)},demoMinutes*60000/DEMO.length);return()=>clearTimeout(t)},[demo,paused,demoStep,busy,loading,demoMinutes]);
 useEffect(()=>{if(!demo||loading)return;setView(DEMO[demoStep].mission);if(demoActions.current.has(demoStep))return;demoActions.current.add(demoStep);if(demoStep===0)mapRef.current?.flyToKarnatakaCoast();if(demoStep===1&&origin&&destination)optimize();if(demoStep===DEMO.length-1)mapRef.current?.flyToIndia();},[demo,demoStep,loading]);
 const startDemo=()=>{demoActions.current.clear();setDemoStep(0);setPaused(false);setDemo(true)};
 const go=(v:Mission)=>{
  if(currentView()!==v){
   const url=new URL(window.location.href);url.searchParams.set('view',v);
   window.history.pushState(null,'',url);
  }
  enterView(v);if(demo)setPaused(true);
 };
 const planFleetRoute=(from:string,to:string)=>{
  if(busy||!data.ports.some(p=>p.id===from)||!data.ports.some(p=>p.id===to)){
   setError('Wait for the port list and current mission to finish before planning this passage.');return;
  }
  setEditPlan(true);setOrigin(from);setDestination(to);setProfileId('chattanooga');setSpeed(12);
  setWindowChoice(0);setPlannedAt('');setWaitingBurn('');setError('');
  setCompared([]);setRoute(null);setComparisonView('spaced');setShowBaseline(false);
  setSelected(null);setFocus(null);go('route');window.scrollTo(0,0);
 };
 const isMap=['control','route'].includes(view);
 const providers=data.providers.filter(p=>!issuesOnly||sourceTone(p.status)==='amber');
 const currentMission=view==='route'&&route?.id?route:null;
 const indianPorts=useMemo(()=>data.ports.filter(isIndianPort).sort((a,b)=>a.name.localeCompare(b.name,'en-IN')),[data.ports]);
 const marine=useMemo(()=>data.marine.map(m=>({...m,current_velocity:m.current_speed_ms??m.current_velocity??null})),[data.marine]);
 const mapVessels=useMemo(()=>data.vessels.map(v=>{return {...v,heading:v.course,track:(v.track||[]).map(p=>Array.isArray(p)?p:[p.longitude,p.latitude]).filter(p=>Number.isFinite(p[0])&&Number.isFinite(p[1])) as [number,number][]}}),[data.vessels]);
 useEffect(()=>{if(route&&window.innerWidth<=1170){setEditPlan(false);window.scrollTo(0,0)}},[route?.id]);
 // Keep the current zoom when inspecting another vessel on the same trip.
 const fitTarget=showingGroup?compared:route;
 useEffect(()=>{
   if(!fitTarget || view!=='route')return;
   const timer=setTimeout(()=>mapRef.current?.flyToRoute(),150);
   return ()=>clearTimeout(timer);
 },[expanded,editPlan,view,fitTarget]);
 const showVessel=(v:any)=>{const vessel=data.vessels.find(x=>x.id===v.id)||v;chooseVessel(vessel);setDetail({title:vessel.name||'Vessel',data:{mmsi:vessel.mmsi,latitude:vessel.latitude,longitude:vessel.longitude,speed_knots:vessel.speed,course_degrees:vessel.course,observed_at:vessel.timestamp,source:vessel.source,provenance:vessel.provenance}})};

 const localMarine=useMemo(()=>{
  let closest, distance=Infinity;
  for(const m of marine){
   if(!Number.isFinite(m.latitude)||!Number.isFinite(m.longitude))continue;
   const d=Math.hypot(m.latitude-center.latitude,(m.longitude-center.longitude)*Math.cos(center.latitude*Math.PI/180));
   if(d<distance){closest=m;distance=d}
  }
  return closest;
 },[marine,center]);
 const previewSource=async(p:any)=>{const lookup:Record<string,string>={ports:'ports',marine:'marine',historical_ais:'vessels',noaa_ais:'vessels',vessel_identity:'vessel_identity',bathymetry:'bathymetry'};const dataset=p.dataset||lookup[p.id];try{const rows=dataset?await api(`data/${dataset}?limit=20`):undefined;const catalogEntry=catalog.find(c=>c.name===p.name||c.id===p.id);setDetail({title:p.name,data:{...p,...catalogEntry,...(rows?{preview:rows}:{})}})}catch(e:any){setError(e.message)}};
 const page=NAV.find(n=>n.id===view)!;
 const matches=(s:string)=>s.toLowerCase().includes(datasetQuery.trim().toLowerCase());
 const sources=data.providers.filter(p=>matches([p.name,p.status,p.provenance,p.detail].join(' ')));
 const datasets=catalog.filter(c=>matches([c.name,c.provider,c.id].join(' ')));
 const sourceCount=data.providers.filter(p=>sourceTone(p.status)==='amber').length;
 const visibleMetric=(value:unknown,d=0)=>loading?'—':num(value,d);
 const departurePort=data.ports.find(p=>p.id===origin);
 const arrivalPort=data.ports.find(p=>p.id===destination);
 // Frame both ports when editing a new passage, without resetting the map on data refreshes.
 useEffect(()=>{
  if(view!=='route'||route||!departurePort||!arrivalPort||origin===destination)return;
  const frame=requestAnimationFrame(()=>mapRef.current?.flyToRoute(departurePort,arrivalPort));
  return ()=>cancelAnimationFrame(frame);
 },[view,origin,destination,!!route,!!departurePort,!!arrivalPort,expanded]);
 const locatePassage=()=>{
   if(checkedRoute)mapRef.current?.flyToRoute();
   else mapRef.current?.flyToRoute(departurePort,arrivalPort);
 };
 return <PriceContext.Provider value={data.fuel_prices}><div className={`app-shell marine-ui view-${view} ${view==='fleet'?'fleet-page':''} ${demo?'presentation':''}`}>
 <OceanHeader view={view} go={go} connection={wsState} lightMode={lightMode} toggleTheme={toggleTheme} command={()=>setCommandOpen(true)}
    context={()=>setDetail({title:'Operational context',data:{mode:'Decision-support prototype',websocket:wsState,providers:data.providers.map(p=>({name:p.name,status:p.status})),notice:'Route estimates require human review.'}})}/>

 <main className="main">
 {view!=='fleet'&&<div className="ocean-title">
   <div><h1>{page.name}</h1><p>{page.caption}</p></div>
   <div className="ocean-actions">
     <span className="ocean-clock"><Clock3 size={14}/>{clock}</span>
     {view==='status'?<button className="secondary" onClick={refresh}><RefreshCw size={15}/>Refresh status</button>
      :view==='route'?route&&<button className="secondary" aria-pressed={editPlan} onClick={()=>setEditPlan(!editPlan)}><RouteIcon size={16}/>{editPlan?'Hide planner':'Edit passage'}</button>
      :view!=='data'&&<button className="primary" onClick={()=>{setEditPlan(true);go('route')}}><Leaf size={16}/>Plan a route<ArrowRight size={15}/></button>}
   </div>
 </div>}
 {error&&<div className="error-banner" role="alert"><TriangleAlert size={16}/>{error}<button aria-label="Dismiss error" onClick={()=>setError('')}><X size={14}/></button></div>}
 {refreshError&&!error&&<div className="error-banner" role="status"><RefreshCw size={16}/>{refreshError}
  <button onClick={refresh} aria-label="Retry dashboard refresh">Retry</button>
  <button aria-label="Dismiss refresh notice" onClick={()=>setRefreshError('')}><X size={14}/></button>
 </div>}
 {isMap&&<>
 {view==='control'&&<div className="ocean-stats">
  <Metric label="Ports in India" scene="port" value={visibleMetric(indianPorts.length)} note="Directory entries" action={()=>{setFocus(null);setDetail({title:'Ports in India',kind:'indian-ports'})}}/>
  <Metric label="Marine forecasts" scene="buoy" value={visibleMetric(marine.length)} note="Sample locations" action={()=>setPanel('map')}/>
  <Metric label="Estimated fuel saved" scene="leaf" value={visibleMetric(data.stats.fuel_saved_t,2)} unit="t" note="Across route plans" action={()=>go('impact')}/>
  <MoneySaved view="overview" scope="Latest forecast-supported plan for each port pair. Repeat plans count once."
   tonnes={!loading&&data.stats.unique_route_scenarios>data.stats.unsupported_route_scenarios?data.stats.fuel_saved_t:null}
   mdo={data.stats.mdo_saved_t} mgo={data.stats.mgo_saved_t}/>
 </div>}
 <div className={`operations ${expanded?'chart-expanded':''} ${route?'has-passage':''} ${editPlan?'':'planner-closed'}`}>
 <div className="map-container"><OceanMap ref={mapRef} lightMode={lightMode} controlInsets={{left:0,right:0}}
   previewPorts={view==='route'&&!route&&origin!==destination?{departure:origin,arrival:destination}:undefined}
   onCameraChange={({latitude,longitude})=>setCenter({latitude,longitude})}
   onLayerChange={(field,visible)=>setLayers(l=>({...l,[field]:visible}))}
  googleMapsKey={key} vessels={mapVessels} ports={view==='control'?indianPorts:data.ports} route={mapRoute} marine={marine} selectedVesselId={selected?.id} onVesselSelect={showVessel} focus={focus} layers={view==='route'?{...layers,vessels:showGreenRouteVessels}:layers} onVesselVisibilityChange={view==='route'?setShowGreenRouteVessels:undefined}/>
  <div className="chart-tools">
   <button title={expanded?'Restore map':'Expand map'} aria-label={expanded?'Restore map':'Expand map'} onClick={()=>setExpanded(!expanded)}>{expanded?<Minimize2 size={16}/>:<Maximize2 size={16}/>}</button>
   {view==='route'?<button onClick={locatePassage}><Navigation size={14}/>{checkedRoute?'Fit route':'Show ports'}</button>
   :<button onClick={()=>mapRef.current?.flyToIndia()}><Globe2 size={14}/>India</button>}
  </div>
 </div>
 {view==="route"&&<section className="left-panel glass">

  <div className="workspace-head"><RouteIcon size={18}/>Passage planner</div>
  <div className="passage-ports"><div>
  <label className="field-label">Departure port</label><PortPicker label="Departure port" ports={data.ports} value={origin} onChange={setOrigin}/>
  <label className="field-label">Arrival port</label><PortPicker label="Arrival port" ports={data.ports} value={destination} onChange={setDestination}/>
  </div><button className="reverse-ports" aria-label="Swap departure and arrival" title="Swap ports" disabled={!!busy} onClick={()=>{setOrigin(destination);setDestination(origin)}}><ArrowUpDown size={16}/></button></div>
 <label className="route-departure vessel-select">
  <span>VESSEL PROFILE</span>
  <select aria-label="Vessel profile" value={profileId} disabled={!!busy} onChange={e=>setProfileId(e.target.value)}>
   <option value="">Custom speed and fuel</option>
   {data.vessel_profiles?.length===3&&<option value="all">Compare all vessel profiles</option>}
   {data.vessel_profiles?.map(p=><option key={p.id} value={p.id}>{vesselLabel(p)}</option>)}
  </select>
 </label>
 {compareAll?<div className="vessel-note">
  <strong>Optimal routes by profile · 12 kn</strong>
  <p>Container ship, tanker and bulk carrier. Each uses its own hull dimensions, engine rating and fuel rate with the same departure and forecasts.</p>
  <small>The comparison may take a few minutes. This preview leaves mission totals unchanged.</small>
 </div>:<><div className="input-pair">
  <label>CRUISE SPEED<div><input aria-label="Cruise speed in knots" type="number" min="4" max="28" value={speed} readOnly={!!profile} onChange={e=>setSpeed(+e.target.value)}/><span>kn</span></div></label>
  <label>FUEL AT THIS SPEED<div><input aria-label="Fuel burn at this cruise speed in tonnes per day" type="number" min="1" max="500" step="any" value={fuel} readOnly={!!profile} onChange={e=>setFuel(+e.target.value)}/><span>t/day</span></div></label>
 </div>
 {profile?<div className="vessel-note">
  <strong>{vesselLabel(profile)} · {profile.dwt.toLocaleString('en-IN')} DWT</strong>
  {profile.hydrodynamics&&<p>{profile.overall_m} m long · {profile.beam_m} m beam · {profile.draft_m} m draft<br/>{num(profile.engine_mcr_kw)} kW rated power</p>}
  <p>{profile.rate_note} {profile.scope_note}</p>
  <a href={profile.source_url} target="_blank" rel="noreferrer">Vessel sheet ↗</a> · Both routes use 12 kn.
 </div>:<p className="route-input-note">Both routes use the same {num(speed,1)} kn cruise speed and reference fuel burn.</p>}</>}
 <label className="route-departure"><span>DEPARTURE TIME · LOCAL</span><input aria-label="Planned departure time" type="datetime-local" value={plannedAt} onChange={e=>setPlannedAt(e.target.value)}/><small>{plannedAt?'Conditions are evaluated as the ship progresses.':'Leave blank to depart now.'}</small></label>
 {!compareAll&&<label className="route-departure"><span>ALSO CHECK LATER DEPARTURES</span>
  <select value={windowHours} onChange={e=>setWindowChoice(Number(e.target.value))} aria-label="Departure flexibility">
   <option value={0}>Only the selected time</option>
   {[6,12,24,48,72,96].map(h=><option key={h} value={h}>Up to {h} hours later</option>)}
  </select>
  {windowHours>0&&<small>Checks the same cruise speed every 6 hours. Timing savings are shown separately.</small>}
 </label>}
 {windowHours>0&&<label className="route-departure"><span>FUEL WHILE WAITING · T/DAY</span>
  <input aria-label="Waiting fuel in tonnes per day" type="number" step="any" min="0" max="500" placeholder="Optional · excluded if blank" value={waitingBurn} onChange={e=>setWaitingBurn(e.target.value)}/>
 </label>}
 <div className="plan-action"><button className="primary wide" onClick={optimize} disabled={!!busy||!origin||!destination||origin===destination||speed<4||speed>28||(!compareAll&&(fuel<=0||fuel>500))}>{busy?<Loader2 className="spin" size={15}/>:<Sparkles size={15}/>} {compareAll?'Compare routes':'Optimize passage'} <ArrowRight size={15}/></button></div><div className="divider"/><div className="panel-heading">PREPARED SCENARIOS</div>{data.scenarios.routes.map((s,i)=><button key={i} className="scenario" onClick={()=>{setOrigin(s.origin_id);setDestination(s.destination_id)}}><Anchor size={13}/>{s.name}<ChevronRight size={13}/></button>)}<p className="safety-note">Fuel-efficiency decision support. Not a certified navigational route.</p>
 </section>}
 {view==="route"&&route&&<section className="right-panel glass" key={showingGroup?compared[0].forecast_reference_time:route.id}>
 {showingGroup&&<VesselComparison routes={compared} selected={route} onSelect={setRoute}
  mode={comparisonView} setMode={setComparisonView} showBaseline={showBaseline} setShowBaseline={setShowBaseline}/>}

 <RouteComparison route={route} chooseTime={fillDeparture} onInspect={()=>setDetail({title:'Route evidence & methodology',data:{route_labels:{baseline:route?.baseline?.route_source || 'Earlier modelled sea route',optimal:'Fuel-saving route selected from the assessed candidates using forecast conditions and coverage. A global optimum is not certified.'},comparison:route?.evidence,departure_window:route?.departure_window,optimization:route?.optimization,assumptions:route?.assumptions,baseline_forecast:route?.baseline?.forecast,optimized_forecast:route?.optimized?.forecast,baseline_effects:route?.baseline?.environment_effects,optimized_effects:route?.optimized?.environment_effects}})}/>
 {currentMission&&<a className="report-button" href={`/api/reports/${currentMission.id}`} target="_blank" rel="noreferrer"><Download size={14}/> Open mission report <ArrowUpRight size={14}/></a>}
 </section>}{view==='control'&&<section className="ocean-inspector">
 <div className="switch-row" role="group" aria-label="Map information">
  <button aria-pressed={panel==='map'} onClick={()=>setPanel('map')}><Waves size={16}/>Ocean conditions</button>
  <button aria-pressed={panel==='sources'} onClick={()=>setPanel('sources')}><Radio size={15}/>Sources</button>
 </div>
 {panel==='map'?<>
  <div className="forecast-reading">
    <div className="forecast-title"><b>Nearest sample</b>{localMarine?.environment_available===false?<Badge tone="amber">Unavailable</Badge>:<Badge tone="blue">Model forecast</Badge>}</div>
    {localMarine?<><p>{num(localMarine.latitude,2)}° lat · {num(localMarine.longitude,2)}° lon</p>
    {localMarine.environment_available===false?<p>This location has no usable forecast for the requested time.</p>:<div className="readings">
     <Reading label="Wave height" value={num(localMarine.wave_height,2)} unit="m"/>
     <Reading label="Wave period" value={num(localMarine.wave_period,1)} unit="s"/>
     <Reading label="Current speed" value={num(localMarine.current_velocity,2)} unit="m/s"/>
     <Reading label="Sea temperature" value={num(localMarine.sea_surface_temperature,1)} unit="°C"/>
    </div>}
    <small><Clock3 size={12}/>{sourceTimeLabel(localMarine.timestamp)}</small></>:<p>{loading?'Loading marine forecasts…':'No forecast samples available.'}</p>}
  </div>
  <div className="layer-title"><Layers size={16}/>Map layers</div>
  <div className="layer-controls">{([
   ['vessels','Vessel signals',Ship],['currents','Ocean currents',Wind],
   ['ports','Ports & harbours',Anchor],['boundaries','Marine boundaries',ShieldCheck]
  ] as const).map(([id,label,Icon])=><button key={id} role="switch" aria-checked={layers[id]} onClick={()=>setLayers(l=>({...l,[id]:!l[id]}))}>
    <Icon size={16}/>{label}<span className={layers[id]?'toggle on':'toggle'}/>
  </button>)}</div>
 </>:<div className="source-list">
  {data.providers.filter(p=>['aisstream','historical_ais','noaa_ais','marine','weather','ports'].includes(p.id)).map(p=>
    <button key={p.id} onClick={()=>previewSource(p)}><div><b>{p.name}</b><ArrowUpRight size={15}/></div>
     <small>{p.records==null?'Connection only':num(p.records)+' records'}</small>
     <Badge tone={sourceTone(p.status)}>{p.status}</Badge>
    </button>)}
  <button onClick={()=>{setDatasetQuery('');setLibrary('sources');go('data')}}>All sources <ArrowRight size={14}/></button>
 </div>}
</section>}{busy&&<div className="map-working"><Loader2 className="spin" size={16}/>{busy}<span>AGENTS RUNNING</span></div>}
 </div><div className="agent-timeline"><div className="timeline-title"><Network size={17}/><span>AGENT ACTIVITY<small>{busy?'Processing mission event':'Structured reasoning trace'}</small></span><Badge tone={busy?'teal':'muted'}>{busy?'WORKING':'STANDBY'}</Badge></div><div className="timeline-events">{trace.length?trace.slice(-5).map((t,i)=><div className="timeline-event" key={`${t.timestamp}-${i}`}><i/><small>{t.agent_name||t.agent}</small><b>{t.message}</b><span>{new Date(t.timestamp).toLocaleTimeString('en-GB')}</span></div>):<div className="timeline-empty"><span className="flow-node"><Radio size={14}/> Observe</span><ChevronRight size={14}/><span className="flow-node"><Network size={14}/> Reason</span><ChevronRight size={14}/><span className="flow-node"><ShieldCheck size={14}/> Verify</span><ChevronRight size={14}/><span className="flow-node"><Flag size={14}/> Recommend</span><p>Run a mission to see the agents’ reasoning.</p></div>}</div><button aria-label="Open agent network" className="icon-button" onClick={()=>go('agents')}><ArrowUpRight size={18}/></button></div></>}
 {!isMap&&<div className="content-page">{view==='data'&&<>
 <div className="library-bar">
  <div className="switch-row" role="group" aria-label="Library">
   <button aria-pressed={library==='sources'} onClick={()=>setLibrary('sources')}>Sources ({sources.length})</button>
   <button aria-pressed={library==='datasets'} onClick={()=>setLibrary('datasets')}>Datasets ({datasets.length})</button>
  </div>
  <div className="input-search"><Search size={16}/><input type="search" aria-label="Filter data sources" value={datasetQuery} onChange={e=>setDatasetQuery(e.target.value)} placeholder="Search sources and datasets"/></div>
 </div>
 {library==='sources'?sources.length?<div className="data-grid">{sources.map(p=>{
  const Icon=p.id==='marine'?Waves:p.id==='ports'?Anchor:p.id==='weather'?Wind:p.id.includes('ais')?Ship:p.id==='google_maps'?Globe2:Database;
  return <article className="data-card" key={p.id}>
   <div className="data-icon"><Icon size={21}/></div><Badge tone={sourceTone(p.status)}>{p.status}</Badge>
   <h3>{p.name}</h3><p>{p.detail||'Provider metadata and local cache.'}</p>
   <strong>{num(p.records)}<small>{p.records==null?'connection only':'loaded records'}</small></strong>
   <div className="data-card-bottom"><span>{p.provenance}</span><button onClick={()=>previewSource(p)}>Inspect <ArrowUpRight size={14}/></button></div>
  </article>})}</div>:<Empty title="No matching sources" detail="Try another search or check the Datasets tab."/>
 :datasets.length?<div className="data-table-wrap"><table><thead><tr><th>Dataset</th><th>Provider</th><th>Records / status</th><th>License</th><th>Inspect</th></tr></thead>
 <tbody>{datasets.map((c,i)=><tr key={i}><td>{c.name||c.id}</td><td>{c.provider}</td><td>{num(c.record_count??c.records)} · {c.status||c.processing_status||'Cached'}</td>
 <td>{typeof c.license==='string'?c.license:'See source terms'}</td><td><button className="icon-button" aria-label={'Inspect '+(c.name||c.id)} onClick={()=>setDetail({title:c.name,data:c})}><ArrowUpRight size={16}/></button></td></tr>)}</tbody></table></div>
 :<Empty title="No matching datasets" detail="Try another search or check the Sources tab."/>}
 <div className="notice"><BookOpen size={19}/><p>Historical observations reflect their collection dates. Check the source and time before comparing them with forecasts.</p></div></>}
 {view==='agents'&&<>
 <div className="network-summary">
  <Network size={24}/><div><h2>Mission workflow</h2><p>{data.agents.length} agents · {trace.length} events this session</p></div>
  <div className="steps"><Radio size={16}/>Observe<ChevronRight size={14}/><Compass size={16}/>Plan<ChevronRight size={14}/><ShieldCheck size={16}/>Verify<ChevronRight size={14}/><BookOpen size={16}/>Report</div>
  <Badge tone={busy?'teal':'muted'}>{busy?'Working':'Standby'}</Badge>
 </div>
 <div className="agent-grid">{data.agents.map((a,i)=>{
  const t=[...trace].reverse().find(t=>t.agent===a.id||t.agent_name===a.name);
  const skipped=t?.status==='SKIPPED';
  const Icon=({orchestrator:Network,environment:Waves,green_route:Leaf,skeptic:ShieldCheck,report:BookOpen} as Record<string,typeof Network>)[a.id]??Compass;
  return <button className={'agent-card '+(t&&!skipped?'completed':'')} key={a.id} onClick={()=>setDetail({title:a.name,data:{...a,latest_trace:t||'No mission event processed in this session.'}})}>
   <span className="agent-number"><ArrowUpRight size={17}/></span><div className="agent-symbol"><Icon size={21}/></div>
   <h3>{a.name}</h3><p>{a.role||a.description}</p><span className="agent-state"><i/>{skipped?'Skipped':t?t.status:a.status||'Standby'}</span>
  </button>
 })}</div>
 <div className="data-table-wrap"><div className="panel-heading">Mission events</div>{trace.length?trace.slice().reverse().map((t,i)=><button className="trace-row" key={i} onClick={()=>setDetail({title:t.agent_name||t.agent,data:t})}><span>{new Date(t.timestamp).toLocaleTimeString('en-GB')}</span><Badge tone="muted">{t.agent_name||t.agent}</Badge><b>{t.status==='SKIPPED'?'SKIPPED · ':''}{t.message}</b><Check size={14}/></button>):<Empty title="Ready for a mission event" detail="Optimize a route to see how the agents evaluated it."/>}</div></>}
 {view==='fleet'&&<FleetImpact ports={data.ports} openRoute={!busy&&data.vessel_profiles?.some(p=>p.id==='chattanooga')?planFleetRoute:undefined}/>}
{view==='impact'&&<>
 <div className="savings-overview">
   <div><Badge>Route estimates</Badge>
    <h2>{visibleMetric(data.stats.unique_route_scenarios)} <span>route pairs</span></h2>
    <p>Each direction counts separately. Only the latest calculation for each pair counts toward savings. Incomplete forecasts contribute zero.</p>
    <button onClick={()=>go('fleet')}>View Fleet Impact <ArrowRight size={15}/></button>
   </div>
   <OceanArt scene="ship"/>
 </div>
 <div className="impact-grid">{[
  {label:'Estimated fuel saved',v:data.stats.fuel_saved_t,unit:'tonnes',icon:Leaf,desc:'Baseline fuel minus optimized fuel for each eligible route. Repeating the same route replaces its previous estimate.'},
  {label:'Estimated CO₂ avoided',v:data.stats.co2_avoided_t,unit:'tonnes',icon:Globe2,desc:'Estimated fuel saved multiplied by the carbon factor for the fuel used in the model.'}
 ].map((m,i)=><button className="impact-card" key={i} onClick={()=>setDetail({title:m.label,data:{methodology:m.desc}})}>
   <m.icon size={22}/><span>{m.label}</span><strong>{visibleMetric(m.v,2)}<small>{m.unit}</small></strong><p>{m.desc}</p><CircleHelp size={16}/>
 </button>)}</div>
 <div className="notice"><ShieldCheck size={19}/><p>These estimates describe planned routes. Actual fuel use requires measurements on board a vessel.</p></div>
</>}
 {view==='status'&&<>
 <div className="library-bar"><div className="switch-row">
  <button aria-pressed={!issuesOnly} onClick={()=>setIssuesOnly(false)}>All providers ({data.providers.length})</button>
  <button aria-pressed={issuesOnly} onClick={()=>setIssuesOnly(true)}>Needs review ({sourceCount})</button>
 </div></div>
 <div className="status-grid">
 {(!issuesOnly||wsState!=='CONNECTED')&&<div className="status-row"><span className={'status-light '+(wsState==='CONNECTED'?'':'warn')}/><div><h3>Mission event connection</h3><p>Receives vessel observations and agent updates.</p></div><span/><Badge tone={wsState==='CONNECTED'?'teal':'amber'}>{wsState}</Badge></div>}
 {providers.map(p=><button key={p.id} className="status-row" onClick={()=>previewSource(p)}>
   <span className={'status-light '+sourceTone(p.status)}/><div><h3>{p.name}</h3><p>{p.detail}</p></div>
   <span>{p.records==null?'Connection only':num(p.records)+' records'}</span><Badge tone={sourceTone(p.status)}>{p.status}</Badge>
 </button>)}
 {issuesOnly&&wsState==='CONNECTED'&&!providers.length&&<Empty title="No issues flagged" detail="All provider checks are clear."/>}
 </div>
 <div className="notice"><ShieldCheck size={22}/><p>Cached records and model forecasts have different update times. Open a provider to inspect its details.</p></div></>}
 </div>}
 <footer><span>Route Optimizer</span><span>Planning prototype · Human review required</span><button onClick={()=>go("data")}>Data sources <ArrowUpRight size={13}/></button></footer>
 </main>
 <AnimatePresence>{demo&&<motion.div className="demo-caption" initial={{opacity:0,y:20}} animate={{opacity:1,y:0}} exit={{opacity:0}} key="demo"><div><Badge>JUDGE DEMO · {demoMinutes} MIN · {String(demoStep+1).padStart(2,'0')} / {String(DEMO.length).padStart(2,'0')}</Badge><h3>{DEMO[demoStep].title}</h3><p>{DEMO[demoStep].subtitle}</p></div><div className="demo-controls"><button aria-label="Previous demo step" onClick={()=>setDemoStep(s=>Math.max(s-1,0))}><ChevronRight className="rotate-180" size={18}/></button><button aria-label={paused?'Resume demo':'Pause demo'} onClick={()=>setPaused(p=>!p)}>{paused?<Play size={18}/>:<Pause size={18}/>}</button><button aria-label="Next demo step" onClick={()=>setDemoStep(s=>Math.min(s+1,DEMO.length-1))}><ChevronRight size={18}/></button><button aria-label="Exit demo" onClick={()=>setDemo(false)}><X size={18}/></button><small>SPACE pause · ← → navigate</small></div></motion.div>}</AnimatePresence>
 <AnimatePresence>{commandOpen&&<motion.div className="modal-backdrop" initial={{opacity:0}} animate={{opacity:1}} exit={{opacity:0}} onClick={()=>setCommandOpen(false)}><motion.div className="command-modal" role="dialog" aria-modal="true" aria-label="Ocean intelligence" initial={{y:15,scale:.98}} animate={{y:0,scale:1}} onClick={e=>e.stopPropagation()}><div className="command-title"><span><Sparkles size={19}/> Ocean intelligence</span><button onClick={()=>setCommandOpen(false)} aria-label="Close command"><X size={18}/></button></div><form onSubmit={e=>{e.preventDefault();submitCommand()}}><Search size={20}/><input autoFocus placeholder="Find a page or ask for a route" value={command} onChange={e=>setCommand(e.target.value)}/><button aria-label="Submit command" type="submit" disabled={!!busy}>{busy?<Loader2 className="spin" size={18}/>:<ArrowRight size={18}/>}</button></form><div className="quick-nav">{NAV.filter(n=>n.name.toLowerCase().includes(command.trim().toLowerCase())||n.short.toLowerCase().includes(command.trim().toLowerCase())).map(n=><button key={n.id} onClick={()=>go(n.id)}><n.icon size={16}/>{n.name}<ChevronRight size={13}/></button>)}</div><div className="command-suggestions">{['Optimize Mangaluru to Kochi'].map(s=><button key={s} onClick={()=>submitCommand(s)}><ArrowUpRight size={14}/>{s}</button>)}</div>{answer&&<div className="command-answer"><Badge>ANALYST ASSISTANT</Badge><p>{answer}</p></div>}<div className="command-footer">Select a page or enter departure and arrival ports to plan a passage.</div></motion.div></motion.div>}</AnimatePresence>
 {detail&&<div className="modal-backdrop" onClick={()=>setDetail(null)}><div className="detail-modal" role="dialog" aria-modal="true" aria-label={detail.title} onClick={e=>e.stopPropagation()}><div className="command-title"><span>{detail.title}</span><button onClick={()=>setDetail(null)} autoFocus aria-label="Close detail"><X size={18}/></button></div>
 {detail.kind==='indian-ports'?<>
  <p>{loading?'Loading Indian ports…':indianPorts.length?`${num(indianPorts.length)} directory entries. Select a port to locate it on the map.`:'No Indian port entries available.'}</p>
  <div className="india-port-list">{indianPorts.map(port=><button className="secondary" key={port.id} onClick={()=>{
   setDetail(null);setSelected(null);setLayers(l=>({...l,ports:true}));setFocus({...port,zoom:9});
  }}><Anchor size={14}/>{port.name}</button>)}</div>
 </>:<><Badge tone="muted">SOURCE & METHODOLOGY</Badge><pre>{JSON.stringify(detail.data,evidencePreview,2)}</pre><button className="secondary" onClick={()=>{const blob=new Blob([JSON.stringify(detail.data,evidencePreview,2)],{type:'application/json'});const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download='route-optimizer-evidence.json';a.click();URL.revokeObjectURL(url)}}><Download size={14}/> Download evidence JSON</button></>}
 </div></div>}
 </div></PriceContext.Provider>
}
function PortPicker({label,ports,value,onChange}:{label:string;ports:Bootstrap['ports'];value:string;onChange:(s:string)=>void}){const [query,setQuery]=useState(''),[open,setOpen]=useState(false),[active,setActive]=useState(0);const chosen=ports.find(p=>p.id===value);const results=ports.filter(p=>`${p.name} ${p.country} ${p.id}`.toLowerCase().includes(query.toLowerCase())).sort((a,b)=>Number(b.country==='India')-Number(a.country==='India')).slice(0,35);const choose=(id:string)=>{onChange(id);setOpen(false);setQuery('')};return <div className="port-picker"><div><Anchor size={14}/><input aria-label={label} role="combobox" aria-expanded={open} aria-controls={`${label.replaceAll(' ','-')}-options`} autoComplete="off" placeholder="Search real world ports" value={open?query:chosen?.name||''} onFocus={()=>{setOpen(true);setQuery('');setActive(0)}} onChange={e=>{setQuery(e.target.value);setOpen(true);setActive(0)}} onBlur={()=>setTimeout(()=>setOpen(false),180)} onKeyDown={e=>{if(e.key==='ArrowDown'){e.preventDefault();setActive(i=>Math.min(i+1,results.length-1))}if(e.key==='ArrowUp'){e.preventDefault();setActive(i=>Math.max(0,i-1))}if(e.key==='Enter'&&results[active]){e.preventDefault();choose(results[active].id)}if(e.key==='Escape')setOpen(false)}}/><ChevronDown size={12}/></div>{open&&<div className="port-options" id={`${label.replaceAll(' ','-')}-options`} role="listbox">{results.map((p,i)=><button key={p.id} role="option" aria-selected={i===active} onMouseDown={e=>e.preventDefault()} onClick={()=>choose(p.id)}><b>{p.name}</b><small>{p.country||'Country unavailable'}</small></button>)}{!results.length&&<p>No matching cached port</p>}</div>}</div>}

function routeDisplayText(text:string){return text.replace(/shortest sea route|shortest-distance route|baseline maritime route/gi,'baseline route').replace(/ocean-aware candidate|ocean-aware route|environment-aware route/gi,'optimal route').replace(/ocean-aware alternatives/gi,'route candidates');}

function RouteComparison({route,onInspect,chooseTime}:{route:any;onInspect:()=>void;chooseTime:(time:string)=>void}){
 if(!route)return null;
 if(route.port_access?.version!==1)return <Empty title="Recalculate this passage" detail="This saved route predates the harbour-side check. Run Green Route again to see the corrected map and fuel comparison."/>;
 if(route.passage_recalculation_reason)return <Empty title="Recalculate this passage" detail={route.passage_recalculation_reason}/>;
 const evidence=route.evidence;
 const vessel=route.fuel_model?.vessel_profile;
 const shipType=vessel?vesselLabel(vessel):'Custom vessel';
 const selection=route.baseline?.route_source?.selection;
 const highestFuel=selection?.method==='highest_estimated_fuel';
 const comparisonComplete=routeComparisonComplete(route);
 const supported=evidence?.status==='SUPPORTED'&&comparisonComplete;
 const insufficient=evidence?.status==='INSUFFICIENT';
 const notes=Array.isArray(evidence?.notes)?evidence.notes.map((note:string)=>routeDisplayText(note)):[];
 const hasSaving=typeof route.savings?.fuel_t==='number'&&route.savings.fuel_t>0;
 const excludedCandidates=(route.optimization?.forecast_gap_repair?.remaining_incomplete_candidates||0)>0;
 const departure=route.forecast_reference_time||route.baseline?.forecast?.requested_time;
 const metrics=[['Distance','distance_nm','nm',1],['Voyage time','duration_hours','h',1],['Estimated fuel','fuel_t','t',3]] as const;
 const coverage=[['Currents','current_coverage_pct'],['Waves','wave_coverage_pct'],['Wind','wind_coverage_pct']] as const;
 return <div className="route-comparison">
  <div className="panel-heading"><span>PASSAGE COMPARISON</span><Badge tone={supported?'teal':'amber'}>MODEL ESTIMATE</Badge></div>
  <h3 className="route-passage-title" aria-label="Calculated passage"><span>{route.origin?.name||route.origin?.id||'Departure'}</span><ArrowRight size={14}/><span>{route.destination?.name||route.destination?.id||'Arrival'}</span></h3>
  <div className="saving-hero"><span>{comparisonComplete?'ESTIMATED FUEL SAVING':'SAVING NOT ESTABLISHED'}</span><strong>{comparisonComplete?<>{num(route.savings?.fuel_pct,2)}<em>%</em></>:'—'}</strong><p>{comparisonComplete?`${num(route.savings?.fuel_t,3)} tonnes fuel · ${num(route.savings?.co2_t,3)} tonnes CO₂`:'Complete forecasts are needed for both routes.'}</p><small>{!comparisonComplete?'Recalculate this passage to check and fill missing forecast data.':highestFuel?'Compared with the highest-fuel eligible AIS path at the same cruise speed.':hasSaving?'Compared with the baseline route at the same cruise speed.':excludedCandidates?'No lower-fuel alternative met the forecast-coverage requirements.':'No lower-fuel passage found in the evaluated candidates.'}</small></div>
  <MoneySaved view="route" {...routeFuelMix(route,comparisonComplete)} vessel={shipType}
   scope={`${route.origin?.name||'Departure'} → ${route.destination?.name||'Arrival'} · ${shipType} · ${num(route.optimized?.speed_knots,1)} kn on both routes`}/>
  <div className="route-fair-comparison"><Compass size={14}/><p>Same cruise speed: <b>{num(route.optimized?.speed_knots,1)} kn</b><small>{departure?`Departure ${sourceTimeLabel(departure)}`:'Departure time unavailable'}</small></p></div>
  <section className={`route-evidence ${supported?'supported':'limited'}`} aria-label="Forecast evidence quality">
   <div>{supported?<ShieldCheck size={15}/>:<TriangleAlert size={15}/>}<b>{supported?'Forecast-supported estimate':insufficient?'Insufficient forecast coverage':evidence?'Limited forecast evidence':'Coverage assessment unavailable'}</b></div>
   {notes.length?<ul>{notes.map((note:string,i:number)=><li key={i}>{note}</li>)}</ul>:<p>{evidence?.label||'This saved calculation does not include the latest forecast evidence checks. Recalculate the passage.'}</p>}
   {evidence?.forecast_horizon_end&&<small>Forecast horizon: {sourceTimeLabel(evidence.forecast_horizon_end)}</small>}
  </section>
  <div className="comparison-head"><span>PASSAGE METRIC</span><span>BASELINE<br/>ROUTE</span><span>OPTIMAL<br/>ROUTE</span></div>
  {metrics.map(([label,key,unit,digits])=><div className="comparison-row" key={key}><span>{label}</span><b>{num(route.baseline?.[key],digits)} <small>{unit}</small></b><b>{num(route.optimized?.[key],digits)} <small>{unit}</small></b></div>)}
  {vessel?.hydrodynamics&&<>
    <div className="comparison-row"><span>Extra fuel for waves</span>{[route.baseline,route.optimized].map((r,i)=><b key={i}>{comparisonComplete?num(r.wave_fuel_t,3):'—'} <small>t</small></b>)}</div>
    <div className="comparison-row"><span>Peak engine load</span>{[route.baseline,route.optimized].map((r,i)=><b key={i}>{comparisonComplete?num(r.peak_engine_pct,1):'—'} <small>%</small></b>)}</div>
  </>}
  <RouteEnvironmentComparison baseline={route.baseline} optimal={route.optimized}/>
  {vessel&&<section className="vessel-note" aria-label="Vessel used for both routes">
    <strong>{vesselLabel(vessel)}</strong>
    <p>{vessel.reference_tpd} t/day at {vessel.speed_knots} kn · {vessel.draft_m} m reference draft</p>
    {vessel.hydrodynamics&&<details className="wave-method">
      <summary>How waves affect this vessel</summary>
      <p>{vessel.overall_m} m overall length · {vessel.beam_m} m beam · {num(vessel.engine_mcr_kw)} kW rated power</p>
      <p>Wave height, period and direction relative to the bow determine the extra power needed to keep 12 knots. Extra wave fuel is included in total fuel.</p>
      <p>{vessel.geometry_note} The model uses an estimated hull fullness of {num(vessel.hydrodynamics.block_coefficient,3)}. Results have not been calibrated against ship logs.</p>
      <a href={vessel.dimensions_url} target="_blank" rel="noreferrer">Ship dimensions ↗</a>
      {vessel.additional_source&&<> · <a href={vessel.additional_source} target="_blank" rel="noreferrer">Length reference ↗</a></>}
      <br/><a href={vessel.hydrodynamics.method_url} target="_blank" rel="noreferrer">{vessel.hydrodynamics.model} ↗</a>
    </details>}
    <details><summary>Fuel assumptions and sources</summary>
     <p>{vessel.rate_note} {vessel.scope_note}</p>
     {route.baseline.fixed_fuel_t!=null&&route.optimized.fixed_fuel_t!=null&&<>
      <p>Baseline · {num(route.baseline.variable_fuel_t,2)} t affected by weather + {num(route.baseline.fixed_fuel_t,2)} t at a fixed daily rate.</p>
      <p>Optimal · {num(route.optimized.variable_fuel_t,2)} t affected by weather + {num(route.optimized.fixed_fuel_t,2)} t at a fixed daily rate.</p>
      <p>Fixed loads run for the time at sea. Port operations are excluded.</p>
     </>}
     <p>Estimated wind area {num(vessel.frontal_area_m2,0)} m² at full load. Draft clearance has not been checked.</p>
     {route.baseline.aux_sensitivity_t&&<p>Changing only auxiliary fuel use gives {route.baseline.aux_sensitivity_t.map((v:number)=>num(v,2)).join('–')} t on the baseline and {route.optimized.aux_sensitivity_t.map((v:number)=>num(v,2)).join('–')} t on the optimal path.</p>}
     <a href={vessel.source_url} target="_blank" rel="noreferrer">Vessel data sheet ↗</a><br/>
     <a href={vessel.area_source} target="_blank" rel="noreferrer">Wind area ↗</a> · <a href={vessel.carbon_source} target="_blank" rel="noreferrer">CO₂ factors ↗</a>
    </details>
   </section>}
  <section className="route-coverage" aria-label="Baseline source">
   <div className="panel-heading">BASELINE SOURCE</div>
   <b>{route.baseline?.route_source?.label || 'Earlier modelled sea route'}</b>
   {highestFuel && <p>{selection.scored_paths===1 ? 'One feasible AIS path was available for this comparison.' : `Highest estimated fuel use among ${selection.scored_paths} feasible AIS paths.`} Fuel was modelled at the selected departure and cruise speed.</p>}
   {highestFuel && selection.fully_covered_paths<selection.scored_paths && <p>Complete forecasts covered {selection.fully_covered_paths} of the {selection.scored_paths} scored paths.</p>}
   {route.baseline?.route_source?.traffic_density?.used ? <p>Estimated from historical commercial traffic. The planner favours waters with more ship reports between the port approaches and any published lanes. <a href={route.baseline.route_source.traffic_density.source_url} target="_blank" rel="noreferrer">World Bank / IMF, 2015–2021</a></p>
    : route.baseline?.route_source?.type==='estimated' && <p>{route.baseline.route_source.routing_guidance?.length
     ? 'No matching AIS voyage was found. Both routes follow the published lanes listed below. The baseline estimates the connecting sections.'
     : 'No matching AIS voyage was found. The baseline estimates the path between the two approaches.'}</p>}
   {route.baseline?.route_source?.routing_guidance?.map((lane:{name:string;direction:string;source_url:string})=>
     <p key={lane.name}><a href={lane.source_url} target="_blank" rel="noreferrer">{lane.name}</a> · {lane.direction}</p>)}
   {!!route.baseline?.route_source?.recorded_fragments?.length && <p>Retained {route.baseline.route_source.recorded_fragments.length} recorded AIS sections from a ship observed at both ports. Gaps between observations are estimated.</p>}
   {!!route.baseline?.route_source?.legs?.length && <p>Source: AIS vessel positions</p>}
   {route.baseline?.route_source?.legs?.map((leg:any)=><p key={leg.mmsi+leg.departure}>{leg.origin_name || leg.origin} → {leg.destination_name || leg.destination}<br/>{leg.vessel || leg.mmsi} · {leg.departure.slice(0,10)} · {leg.position_count} positions<br/>{leg.sources.join(', ')}</p>)}
   {!!route.baseline?.route_source?.estimated_joins?.length && <p>Amber sections connect recorded legs at a shared port. Both routes include those estimated sections.</p>}
  </section>
  <section className="route-coverage" aria-label="Passage endpoints">
   <div className="panel-heading">PASSAGE ENDPOINTS</div>
   {(['origin','destination'] as const).map(role=>{
    const endpoint=route.port_access[role];
    return <p key={role}><b>{route[role]?.name}</b> · {endpoint.label}<br/>
     {num(endpoint.distance_to_port_pin_km,1)} km from the port marker
     {endpoint.source_url && <> · <a href={endpoint.source_url} target="_blank" rel="noreferrer">Source</a></>}
    </p>;
   })}
   <small>Both routes use these endpoints. Fuel and distance cover only the line drawn on the map.</small>
   {route.passage_restrictions?.palk_region_in_graph && <p>Ocean-going cargo routes avoid the shallow crossing near Rameswaram. <a href={route.passage_restrictions.sources[0]} target="_blank" rel="noreferrer">Pamban Port</a> · <a href={route.passage_restrictions.sources[1]} target="_blank" rel="noreferrer">Shipping ministry report</a></p>}
  </section>


  <DepartureWindow key={route.id} goal={route.fuel_goal} plan={route.departure_window} scheduled={comparisonComplete?route.savings?.fuel_pct:null} choose={chooseTime}/>
  {route.forecast_data?.model_summary&&<section className="route-coverage" aria-label="Forecast model comparison">
   <div className="panel-heading">FORECAST MODELS · OPEN-METEO</div>
   {(['marine','weather'] as const).map(kind=>{
    const data=route.forecast_data.model_summary[kind];
    if(!data)return null;
    return <p key={kind}><b>{kind==='marine'?'Sea conditions':'Wind'}</b> · {Object.keys(data.model_sample_hours).join(', ')}
      {data.mean_range!=null&&<><br/>Average {kind==='marine'?'wave height':'wind speed'} difference across models · {num(data.mean_range,2)} {data.unit}</>}</p>;
   })}
   <small>Differences cover forecast locations and hours with multiple predictions. Currents come from one model. Agreement does not establish accuracy.</small>
  </section>}





  {route.forecast_data&&<section className="route-coverage" aria-label="Forecast freshness"><div className="panel-heading"><span>FORECAST UPDATES</span><Badge tone={route.forecast_data.status==='FRESH'?'teal':'amber'}>{route.forecast_data.status==='FRESH'?'RECENT DOWNLOAD':route.forecast_data.status==='STALE'?'OLDER DOWNLOAD':'AGE UNKNOWN'}</Badge></div><p>{route.forecast_data.oldest_download_at?`Oldest data used: ${sourceTimeLabel(route.forecast_data.oldest_download_at)}`:'Download time unavailable.'}</p><p>{route.forecast_data.corridor_status==='AVAILABLE'?`Additional forecasts sampled around this passage, roughly ${num(route.forecast_data.target_spacing_km,0)} km apart.`:'Using regional forecast locations; local conditions may be missed.'}</p>{route.optimization?.forecast_gap_repair?.attempts>0&&<p>Additional forecasts were requested along uncovered sections. Both routes were checked again with the expanded data.</p>}<p>{route.optimization?.candidates_evaluated||1} distinct passages assessed at the same cruise speed.</p><small>Prediction error has not yet been measured against real voyages. A recent download does not guarantee an accurate forecast.</small></section>}







  <section className="route-coverage" aria-label="Forecast coverage comparison"><div className="panel-heading">FORECAST COVERAGE</div><div className="comparison-head"><span>BY ROUTE DISTANCE</span><span>BASELINE</span><span>OPTIMAL</span></div>{coverage.map(([label,key])=><div className="comparison-row" key={key}><span>{label}</span><b>{num(route.baseline?.[key],1)}<small> %</small></b><b>{num(route.optimized?.[key],1)}<small> %</small></b></div>)}<p>Coverage shows where valid conditions were available at the ship’s estimated passage time.</p></section>
  <div className="why-card"><Sparkles size={16}/><b>Why this passage?</b><p>{typeof route.explanation==='string'?routeDisplayText(route.explanation):JSON.stringify(route.explanation)}</p></div>
  <button className="secondary wide" onClick={onInspect}><BookOpen size={14}/> Inspect evidence & methodology</button>
  <p className="route-model-note">Fuel and CO₂ are estimates from an illustrative vessel model. Savings can be small or zero; voyage validation is required.</p>
 </div>;
}
