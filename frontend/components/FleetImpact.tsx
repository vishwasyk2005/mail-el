'use client';
import {useCallback,useEffect,useMemo,useRef,useState} from 'react';
import {Anchor,ArrowRight,BookOpen,ChevronLeft,ChevronRight,Download,LayoutDashboard,Leaf,MapPin,Radio,RefreshCw,Ship,Upload,Wind,X} from 'lucide-react';
import {api,isIndianPort,num,type Port} from '../lib/types';
import {dailyCsv,formatDay,formatTonnes,istDate,shiftDay,type Fleet,type Passage,type Point,type PortPair} from '../lib/fleet';
import PortPairEstimates from './PortPairEstimates';
import type {FleetHeading,OpenRoute} from './FleetPlanner';
import VoyageCase from './VoyageCase';
import MoneySaved from './MoneySaved';

const localTime=(value:string)=>new Date(value).toLocaleString('en-IN',{timeZone:'Asia/Kolkata',day:'numeric',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit',hour12:false});
const project=([lon,lat]:Point)=>[(lon-65)*15,(27.5-lat)*15.6];
const path=(points:Point[])=>'M'+points.map(p=>project(p).map(n=>n.toFixed(2)).join(',')).join('L');

function Coverage({report,pairs,ports,selected}:{report?:Fleet;pairs?:PortPair[];ports:Port[];selected:string}) {
 const [land,setLand]=useState('');
 const [unavailable,setUnavailable]=useState(false);
 useEffect(()=>{
  let live=true;
  api('map/land').then(geo=>{
   const shapes=geo.features.flatMap((f:any)=>f.geometry.type==='Polygon'?[f.geometry.coordinates]:f.geometry.type==='MultiPolygon'?f.geometry.coordinates:[]);
   if(live)setLand(shapes.map((poly:Point[][])=>poly.map(r=>path(r)+'Z').join('')).join(''));
  }).catch(()=>{if(live)setUnavailable(true)});
  return ()=>{live=false};
 },[]);
 const included=(report?.voyages??pairs??[]).filter(v=>v.status==='included'&&(!selected||selected===v.id));
 const domestic=ports.filter(isIndianPort);
 return <article className="fi-map fi-card">
  <header><h3>{report?'Track coverage':'Simulated routes'}</h3><span>{report?report.ports+' Indian ports':included.length+' shown · 12 kn'}</span></header>
  <svg role="img" aria-label={report?'Regional AIS detections and assessed voyages':'Modelled paths between reported port calls'} viewBox="0 0 490 368">
   <defs><pattern id="fleet-grid" width="45" height="46.8" patternUnits="userSpaceOnUse"><path d="M45 0H0V46.8" stroke="#23404b" strokeWidth=".7" fill="none"/></pattern></defs>
   <rect width="490" height="368" fill="url(#fleet-grid)"/>
   <path d={land} fill="#223c40" stroke="#39605e" strokeWidth=".8" fillRule="evenodd"/>
   <g fill="#8daaa9" textAnchor="middle" fontSize="11" letterSpacing="1.1">
    <text x="193" y="117" fontWeight="600" letterSpacing="4">INDIA</text>
    <text x="77" y="205">Arabian Sea</text><text x="326" y="197">Bay of Bengal</text>
    <text x="200" y="356" fontSize="9">Sri Lanka</text>
   </g>
   {domestic.map(p=>{const [x,y]=project([p.longitude,p.latitude]);return <circle key={p.id} cx={x} cy={y} r="2.5" fill="#102729" stroke="#a4c4c0" strokeWidth="1.1"><title>{p.name}</title></circle>})}
   {report?.cells.map(([lon,lat,n])=>{const [x,y]=project([lon,lat]);return <circle key={lon+','+lat} cx={x} cy={y} r={Math.min(11,2.5+Math.sqrt(n))} fill="#62c5f6" fillOpacity=".38" stroke="#80d4ff" strokeWidth=".85"><title>{n+' ships in this area'}</title></circle>})}
   {included.map(v=><g key={v.id}><title>{v.origin+' to '+v.destination}</title>
    {v.baseline_path&&<path d={path(v.baseline_path)} fill="none" stroke="#eeb974" strokeWidth="3.5" strokeDasharray="5 3"/>}
    {v.optimal_path&&<path d={path(v.optimal_path)} fill="none" stroke="#71f5c6" strokeWidth="1.9"/>}
   </g>)}
  </svg>
  {report?<><div className="fi-key"><span>Indian port</span><span>AIS detections</span>{!!included.length&&<><span>Recorded</span><span>Green Route</span></>}</div>
  <p>{unavailable?'Coastline unavailable. ':''}{report.near_ports.length?'Ships within 25 km · '+report.near_ports.slice(0,5).map(([p,n])=>p+' ('+n+')').join(', '):'No ships recorded within 25 km of a listed Indian port.'}</p></>:
  <><div className="vc-legend"><span>Estimated baseline</span><span>Green Route</span></div>
   <p>{unavailable?'Coastline unavailable. ':''}{included.length?'Both lines are calculated. The ship’s actual course is unknown.':'No assessed routes for this day.'}</p></>}
 </article>
}

function PortCalls({days,day}:{days:Fleet['port_calls'];day:string}){
 const [picked,select]=useState('');
 if(!days?.length)return null;
 const row=days.find(r=>r.date===(picked||day))??days[days.length-1];
 return <article className="fi-card fi-ports">
  <header><h3>Indian port activity <span>Separate historical sample</span></h3>
   <select aria-label="PortWatch reference day in UTC" value={row.date} onChange={e=>select(e.target.value)}>
    {[...days].reverse().map(r=><option key={r.date} value={r.date}>{formatDay(r.date)} UTC</option>)}
   </select>
  </header>
  {row.calls===null?<p>No count available for this UTC day.</p>:
   <div className="fi-port-grid"><div><strong>{row.calls}</strong><small>Calls at {row.ports} Indian ports</small></div>
    {row.leaders.map(([name,count])=><div key={name}><strong>{count}</strong><small>{name}</small></div>)}</div>}
  <p>These counts include international arrivals and provide no sailing paths. They do not enter the fuel total. Source · Kpler, UN Global Platform, <a href="https://portwatch.imf.org/pages/faqs" target="_blank" rel="noreferrer">IMF PortWatch</a> via a <a href="https://github.com/yieldchaser/Shipping/blob/main/docs/DATASETS.md" target="_blank" rel="noreferrer">public research archive ↗</a></p>
 </article>
}

function ImportCsv({done,close}:{done:(date:string,n:number)=>void;close:()=>void}) {
 const [source,setSource]=useState(''),[file,setFile]=useState<File|null>(null),[working,setWorking]=useState(false),[error,setError]=useState('');
 return <form className="fi-card fi-import" onSubmit={async e=>{
  e.preventDefault();
  if(!file||working)return;
  if(file.size>20*1024*1024){setError('Choose a file up to 20 MB.');return}
  setWorking(true);setError('');
  try{
   const response=await fetch('/api/fleet/import?source='+encodeURIComponent(source.trim()),{method:'POST',headers:{'Content-Type':'text/csv'},body:file});
   const body=await response.json();
   if(!response.ok)throw new Error(typeof body.detail==='string'?body.detail:'Check your source name and CSV columns.');
   done(istDate(body.latest),body.positions);
  }catch(err:any){setError(err.message);setWorking(false)}
 }}>
  <header><h3>Import historical AIS</h3><button type="button" onClick={close} disabled={working} aria-label="Close import"><X size={15}/></button></header>
  <p>Use a provider export with full tracks and time in both ports. The app stores positions in the local Fleet Impact archive. Identical reports count once. To calculate fuel, Green Route also needs archived forecasts from the 24 hours before departure.</p>
  <code>mmsi,timestamp,latitude,longitude,speed,type,name</code>
  <p>Use UTC timestamps, decimal degrees and speed over ground in knots. Enter container, tanker or bulk carrier when the source confirms it. Name is optional. A generic cargo code cannot identify a hull.</p>
  <div className="fi-row"><input type="text" value={source} placeholder="Provider or dataset" aria-label="Provider or dataset" required minLength={3} maxLength={90} onChange={e=>setSource(e.target.value)}/>
   <input type="file" accept=".csv,text/csv" aria-label="Position CSV" required onChange={e=>setFile(e.target.files?.[0]??null)}/>
   <button className="fi-cta" disabled={working||!file||source.trim().length<3}>{working?'Importing…':'Import and analyse'}</button>
   <a href="data:text/csv;charset=utf-8,mmsi%2Ctimestamp%2Clatitude%2Clongitude%2Cspeed%2Ctype%2Cname%0D%0A" download="fleet-positions.csv">CSV template</a>
  </div>
  {error&&<p className="fi-warn" role="alert">{error}</p>}
 </form>
}

function VoyageRow({v,report,selected,choose}:{v:Passage;report:Fleet;selected:boolean;choose:()=>void}){
 return <tr><td>{v.ship}<small>{v.kind||'Unspecified class'} · {num(v.reports)} positions</small></td>
 <td>{v.origin} <ArrowRight size={12}/> {v.destination}<small>Arrived {localTime(v.arrival)} IST</small></td>
 <td>{v.profile||'—'}<small>{v.profile?'Reference ship at 12 kn':'No matched profile'}</small></td>
 <td>{formatTonnes(v.baseline_t)}</td><td>{formatTonnes(v.optimal_t)}</td>
 <td>{v.status==='included'?<b>{formatTonnes(v.saved_t)}</b>:report.reasons[v.status]}</td>
 <td><details><summary>Evidence</summary><small>{v.sources.join(' · ')}<br/>Departed {localTime(v.departure)} IST{v.download&&<><br/>Forecast downloaded {localTime(v.download)} IST<br/>{v.snapshot}</>}</small></details>
 {v.status==='included'&&<button onClick={choose} aria-pressed={selected}>{selected?'Show all':'Isolate on map'}</button>}</td></tr>
}

export default function FleetImpact({ports,openRoute}:{ports:Port[];openRoute?:OpenRoute}) {
 const [mode,setMode]=useState(()=>{
  const query=new URLSearchParams(typeof window==='undefined'?'':window.location.search);
  const view=query.get('case');
  return view==='indus'||view==='ais'||view==='ports'?view:query.has('day')?'ports':'planner';
 });
 const heading:FleetHeading=(actions,period)=><div className="fi-pagehead">
  <div className="fi-titlebar">
   <div><h1>Fleet Impact</h1>{mode!=='ais'&&<span className="fi-sim">12 kn simulation</span>}</div>
   {actions&&<div className="fi-actions">{actions}</div>}
  </div>
  <div className="fi-navrow">
   <div className="fi-nav" role="group" aria-label="Fleet Impact view">
    <button aria-pressed={mode==='planner'} onClick={()=>setMode('planner')}><LayoutDashboard/>Fleet planner</button>
    <button aria-pressed={mode==='ports'} onClick={()=>setMode('ports')}><Anchor/>Port calls</button>
    <button aria-pressed={mode==='ais'} onClick={()=>setMode('ais')}><Radio/>AIS daily totals</button>
    <button aria-pressed={mode==='indus'} onClick={()=>setMode('indus')} title="Chennai to Visakhapatnam"><BookOpen/>Case study</button>
   </div>
   {period}
  </div>
 </div>;
 return <>
  {(mode==='ais'||mode==='indus')&&heading()}
  {mode==='indus'?<VoyageCase/>:mode==='ais'?<DailyFleet ports={ports}/>:
   <PortPairEstimates heading={heading} planning={mode==='planner'} showDay={()=>setMode('ports')} openRoute={openRoute}
    map={(pairs,selected)=><Coverage pairs={pairs} ports={ports} selected={selected}/>}/>}
 </>;
}

function DailyFleet({ports}:{ports:Port[]}) {
 const [report,setReport]=useState<Fleet|null>(null),[error,setError]=useState(''),[status,setStatus]=useState('');
 const [loading,setLoading]=useState(false),[open,setOpen]=useState(false),[selected,setSelected]=useState('');
 const [mode,setMode]=useState<'ships'|'saved_t'>('ships');
 const ticket=useRef(0);
 const load=useCallback(async(day?:string,analyse=false,quiet=false)=>{
  const seq=++ticket.current;
  if(!quiet){setLoading(true);setSelected('')}
  setError('');
  try{
   const r=await api<Fleet>('fleet/'+(analyse?'analyse':'impact')+(day?'?day='+day:''),analyse?{}:undefined);
   if(seq===ticket.current)setReport(r);
  }catch(e:any){if(seq===ticket.current)setError(e.message)}
  finally{if(seq===ticket.current)setLoading(false)}
 },[]);
 useEffect(()=>{load(undefined,true);return ()=>{ticket.current++}},[load]);
 useEffect(()=>{
  if(!report||error||loading)return;
  const timer=setTimeout(()=>load(report.day,false,true),report.running?3500:120000);
  return ()=>clearTimeout(timer);
 },[report,error,loading,load]);
 const url=useMemo(()=>report?'data:text/csv;charset=utf-8,'+encodeURIComponent(dailyCsv(report.daily)):'',[report]);
 if(!report)return <div className="fleet"><div className="fi-card fi-progress" role="status">{error||'Reading archived vessel positions…'}{error&&<button onClick={()=>load()}>Retry</button>}</div></div>;
 const d=report.daily[report.daily.length-1],day=report.day;
 const go=(value:string)=>{if(value&&value<=report.today){setStatus('');load(value,true)}};
 const max=Math.max(0,...report.daily.map(x=>Math.abs(x[mode]||0)));
 const activity=mode==='ships';
 const reviewing=report.running;
 return <section className="fleet" aria-busy={loading}>
  <div className="fi-toolbar">
   <div className="fi-row">
    <span className="fi-label">Arrival day · IST</span>
    <div className="fi-date">
     <button aria-label="Previous day" onClick={()=>go(shiftDay(day,-1))}><ChevronLeft size={15}/></button>
     <input type="date" aria-label="Arrival day in India" max={report.today} value={day} onChange={e=>go(e.target.value)}/>
     <button aria-label="Next day" disabled={day>=report.today} onClick={()=>go(shiftDay(day,1))}><ChevronRight size={15}/></button>
    </div>
    {report.latest_day&&report.latest_day!==day&&<button onClick={()=>go(report.latest_day!)}>Latest AIS</button>}
    {day!==report.today&&<button onClick={()=>go(report.today)}>Today</button>}
   </div>
   <div className="fi-row"><a href={url} download={'fleet-30-days-'+day+'.csv'}><Download size={14}/>30-day CSV</a>
    <button onClick={()=>setOpen(!open)} aria-expanded={open}><Upload size={14}/>Import AIS</button>
    <button className="fi-cta" onClick={()=>load(day,true)} disabled={loading||reviewing}><RefreshCw size={14} className={loading||reviewing?'fi-spin':''}/>{reviewing?'Analysing…':'Refresh & analyse'}</button>
   </div>
  </div>
  {open&&<ImportCsv close={()=>setOpen(false)} done={(date,n)=>{setOpen(false);setStatus(num(n)+' position records read. Identical reports count once.');load(date,true)}}/>}
  {error&&<div className="fi-alert" role="alert">{error} Showing the last loaded report. <button onClick={()=>load(day)}>Retry</button></div>}
  {status&&<div className="fi-alert" role="status">{status}</div>}
  <div className="fi-stats">
   <div><span><Leaf/>Potential fuel saved</span><strong>{formatTonnes(d.saved_t)}</strong><small>{d.percent===null?'No assessed voyages':num(d.percent,2)+'% of modelled baseline fuel'}</small></div>
   <div><span><Wind/>Potential CO₂ avoided</span><strong>{formatTonnes(d.co2_t)}</strong><small>{d.included?'Based on the reference fuels':'Requires a fuel comparison'}</small></div>
   <div><span><Ship/>Voyages assessed</span><strong>{num(d.included)} <em>/ {num(d.completed)}</em></strong><small>Of recorded domestic arrivals</small></div>
   <div><span><MapPin/>Ships near Indian ports</span><strong>{num(report.nearby)}</strong><small>Within 25 km · {num(report.ports)} ports tracked</small></div>
   <MoneySaved view="daily" tonnes={d.saved_t} mdo={d.mdo_saved_t} mgo={d.mgo_saved_t}
    scope={'Assessed AIS voyages arriving on '+formatDay(d.date)+' · Reference ship profiles'}/>
  </div>
  <div className="fi-layout">
   <div className="fi-left">
    <article className="fi-card">
     <header><h3>{formatDay(day)}</h3><span className={d.included?'fi-ok':'fi-warn'}>{reviewing?'Analysing tracks':d.included?'Model estimate':d.completed?'Pending evidence':'Insufficient tracks'}</span></header>
     <div className="fi-counts">
      {[[d.reports,'Regional positions'],[d.ships,'Distinct ships'],[d.completed,'Domestic voyages']].map(([val,label])=><div key={label}><strong>{num(val)}</strong><small>{label}</small></div>)}
     </div>
     <p>{d.included?<>Estimated fuel use is <b>{formatTonnes(d.baseline_t)}</b> on recorded routes and <b>{formatTonnes(d.optimal_t)}</b> on Green Route. Only the assessed voyages contribute.</>:d.pending?reviewing?'Replaying eligible voyages with the archived departure forecasts.':'Run the comparisons to calculate savings for eligible voyages.':d.completed?'See the voyage table for the checks that prevented a fuel estimate.':!d.reports?'No regional AIS positions were recorded for this day.':'No continuous track connects two Indian port calls. A ship sighting alone cannot establish a voyage or its fuel use.'}</p>
     <p className="fi-muted">Latest AIS {report.latest?localTime(report.latest)+' IST':'unavailable'} · {num(report.source_count)} ships in the regional archive</p>
    </article>
    <article className="fi-card fi-history">
     <header><h3>30-day history</h3><div className="fi-toggle"><button aria-pressed={activity} onClick={()=>setMode('ships')}>Ships</button><button aria-pressed={!activity} onClick={()=>setMode('saved_t')}>Fuel saved</button></div></header>
     <div className="fi-bars">
      {!max&&<span>{activity?'No AIS reports in this period':report.daily.some(x=>x.included)?'No savings on the assessed voyages':'No voyages assessed in this period'}</span>}
      {report.daily.map(x=>{
       const value=x[mode];
       const label=formatDay(x.date)+' · '+(activity?num(value)+' regional ships':value===null?'Not assessed':formatTonnes(value));
       return <button key={x.date} disabled={loading} aria-label={label} title={label} aria-pressed={day===x.date} onClick={()=>go(x.date)}><i data-missing={value===null||activity&&!value} style={{height:value&&max?Math.max(6,Math.abs(value)/max*100)+'%':'3px'}}/></button>
      })}
     </div>
     <div className="fi-axis"><span>{formatDay(report.daily[0].date)}</span><span>{formatDay(day)}</span></div>
     <p>{activity?'Distinct ships in the regional feed, including nearby international waters.':'Daily potential savings on assessed voyages. Grey marks indicate missing estimates.'} Select a day to inspect it.</p>
    </article>
   </div>
   <Coverage report={report} ports={ports} selected={selected}/>
  </div>
  <article className="fi-card">
   <header><h3>Domestic voyage log</h3><span>{d.included} assessed · {d.completed-d.included-d.pending} excluded · {d.pending} pending</span></header>
   {report.voyages.length?<div className="fi-scroll"><table><thead><tr>{['Vessel','Passage','Model profile','Baseline','Optimal','Potential saving','Source'].map(x=><th key={x}>{x}</th>)}</tr></thead><tbody>{report.voyages.map(v=><VoyageRow key={v.id} v={v} report={report} selected={selected===v.id} choose={()=>setSelected(selected===v.id?'':v.id)}/>)}</tbody></table></div>:
    <p>A dash means the saving is unknown. Import historical AIS with port stays and vessel classes to assess voyages. <button onClick={()=>{setOpen(true);window.scrollTo({top:0,behavior:'smooth'})}}>Import positions <ArrowRight size={13}/></button></p>}
   <details className="fi-method"><summary>How the estimate works</summary>
    <p>Each recorded leg counts once on its arrival date in India. A journey lasting several days contributes its full potential saving on arrival. Port calls require at least 10 minutes near a port at 1 knot or less. Gaps over an hour break a track.</p>
    <p>The recorded course and Green Route use the same departure, forecast field and 12 knots through water. Both must pass the model checks with current, wave and wind coverage. Tankers, container ships and bulk carriers use one reference ship per class. Missing data and unsupported classes are excluded.</p>
    <p>Estimates cover the assessed sample only. They cannot establish nationwide savings or fuel actually consumed. <a href="https://www.vesselfinder.com/historical-ais-data" target="_blank" rel="noreferrer">Historical track options ↗</a></p>
   </details>
  </article>
  <PortCalls key={day} days={report.port_calls} day={day}/>
 </section>
}
