'use client';
import {useCallback,useEffect,useRef,useState,type ReactNode} from 'react';
import {ArrowRight,Download,Leaf,RefreshCw,Ship,Wind} from 'lucide-react';
import {api,num} from '../lib/types';
import FleetPlanner,{type OpenRoute,type FleetHeading} from './FleetPlanner';
import MoneySaved from './MoneySaved';
import {formatDay,formatTonnes,istDate,portPairCsv,type PortPair,type PortPairReport} from '../lib/fleet';

const stamp=(value:string)=>new Date(value).toLocaleString('en-IN',{
 timeZone:'Asia/Kolkata',day:'numeric',month:'short',hour:'2-digit',minute:'2-digit',hour12:false
});

type Props={heading:FleetHeading;map:(pairs:PortPair[],selected:string)=>ReactNode;planning:boolean;showDay:()=>void;openRoute?:OpenRoute};
export default function PortPairEstimates({heading,map,planning,showDay,openRoute}:Props){
 const [data,setData]=useState<PortPairReport|null>(null);
 const [picked,pick]=useState(()=>typeof window==='undefined'?'':new URLSearchParams(window.location.search).get('day')||'');
 const [selected,select]=useState('');
 const [error,setError]=useState('');
 const [waiting,setWaiting]=useState(false);
 const ticket=useRef(0);
 const load=useCallback(async(refresh=false)=>{
  const current=++ticket.current;
  setError('');
  setWaiting(true);
  try{
   const report=await api<PortPairReport>('fleet/port-pairs',refresh?{}:undefined);
   if(current===ticket.current)setData(report);
  }catch(e:any){if(current===ticket.current)setError(e.message)}
  finally{if(current===ticket.current)setWaiting(false)}
 },[]);
 useEffect(()=>{load();return ()=>{ticket.current++}},[load]);
 useEffect(()=>{
  if(!data||waiting||error)return;
  const timer=setTimeout(()=>load(),data.running?4500:180000);
  return ()=>clearTimeout(timer);
 },[data,waiting,error,load]);
 if(!data)return <>{heading()}<section className="fleet"><div className="fi-card fi-progress" role="status">
  {error||'Checking the latest port-call report…'}{error&&<button onClick={()=>load()}>Retry</button>}
 </div></section></>;

 const days=[...data.daily].reverse();
 const d=days.find(x=>x.date===picked)??days.find(x=>x.included)??days.find(x=>x.completed)??days[0];
 const rows=data.voyages.filter(v=>istDate(v.arrival)===d.date);
 const focus=rows.find(v=>v.id===selected&&v.status==='included')?.id??'';
 const peak=Math.max(...days.map(x=>Math.abs(x.saved_t??0)));
 const go=(day:string)=>{pick(day);select('')};
 const busy=waiting||data.running;
 const count=days.reduce((n,x)=>n+x.included,0);
 const refresh=<button className="fi-cta" disabled={busy} onClick={()=>load(true)}><RefreshCw size={14} className={busy?'fi-spin':''}/>{data.running?'Updating…':'Refresh port calls'}</button>;
 return <>
  {!planning&&heading()}
  {(error||data.running||data.progress&&data.progress!=='Refresh finished.')&&<div className="fleet fp-status">
   {error&&<div className="fi-alert" role="alert">{error} Showing the last report. <button onClick={()=>load()}>Retry</button></div>}
   {data.progress&&<small role="status">{data.progress}{data.running?' The previous report stays visible during the check.':''}</small>}
  </div>}
  <div hidden={!planning}>
   <FleetPlanner heading={heading} data={data} tools={refresh} openRoute={openRoute} inspect={(day,id)=>{pick(day);select(id);showDay();window.scrollTo(0,0)}}/>
  </div>
  {!planning&&<section className="fleet fi-ports">
  <div className="fi-toolbar">
   <div className="fi-row">
    <label className="fi-label" htmlFor="pair-day">Arrival day · IST</label>
    <select id="pair-day" value={d.date} onChange={e=>go(e.target.value)}>
     {days.map(x=><option key={x.date} value={x.date}>{formatDay(x.date)} · {x.included?x.included+' assessed':x.completed?'Excluded':'No pairs'}</option>)}
    </select>
   </div>
   <div className="fi-row">
    <a href={'data:text/csv;charset=utf-8,'+encodeURIComponent(portPairCsv(data.daily))} download={'port-call-estimates-'+days[0].date+'.csv'}><Download size={14}/>30-day CSV</a>
    {refresh}
   </div>
  </div>
  <small><b>Simulation · 12 kn</b> &nbsp; Real port calls set the endpoints and departure time. Both routes use the same reference container ship and past weather. Results cover this sample only.</small>
  <div className="fi-stats">
   <div><span><Leaf/>Potential fuel saved</span><strong>{formatTonnes(d.saved_t)}</strong><small>{d.percent===null?'No eligible comparisons':num(d.percent,2)+'% of baseline fuel'}</small></div>
   <div><span><Wind/>Potential CO₂ avoided</span><strong>{formatTonnes(d.co2_t)}</strong><small>From modelled fuel use</small></div>
   <div><span><Ship/>Passages assessed</span><strong>{d.included} <em>/ {d.completed}</em></strong><small>Reported pairs on {formatDay(d.date)}</small></div>
   <div><span>Days with estimates</span><strong>{days.filter(x=>x.included).length} <em>/ 30</em></strong><small>{count} of {data.voyages.length} passages assessed</small></div>
   <MoneySaved view="daily" tonnes={d.saved_t} scope={'Modelled container ship trips arriving on '+formatDay(d.date)+' · Port calls'}/>
  </div>
  <div className="fi-layout">
   <div className="fi-left">
    <article className="fi-card">
     <header><h3>{formatDay(d.date)}</h3><span className="fi-ok">Arrival in India</span></header>
     {d.included?<><div className="fi-counts">
      <div><strong>{formatTonnes(d.baseline_t)}</strong><small>Baseline fuel</small></div>
      <div><strong>{formatTonnes(d.optimal_t)}</strong><small>Green Route fuel</small></div>
      <div><strong>{d.ships}</strong><small>Ships with port pairs</small></div>
     </div><p>Each passage counts once on its reported arrival day. The saving covers the whole sailing. Actual fuel use and nationwide savings remain unknown.</p></>:
     <p>{d.completed?'These passages failed a check. See the reasons in the table below.':'No matching port calls for this day. Choose another date or refresh port calls.'} A dash means the saving is unknown.</p>}
    </article>
    <article className="fi-card fi-history">
     <header><h3>Daily potential fuel savings</h3><span>30 days</span></header>
     <div className="fi-bars">
      {data.daily.map(x=>{
       const label=formatDay(x.date)+' · '+(x.saved_t==null?'No estimate':formatTonnes(x.saved_t));
       return <button key={x.date} aria-label={label} title={label} aria-pressed={x.date===d.date} onClick={()=>go(x.date)}>
        <i data-missing={x.saved_t==null} style={{height:peak&&x.saved_t?Math.max(6,100*Math.abs(x.saved_t)/peak)+'%':'3px'}}/>
       </button>
      })}
     </div>
     <div className="fi-axis"><span>{formatDay(data.daily[0].date)}</span><span>{formatDay(days[0].date)}</span></div>
     <p>Choose a bar to see the ships. Grey marks mean no estimate.</p>
     <p className={data.scanned<data.watched?'fi-warn':''}>{data.checked?'Last check '+stamp(data.checked)+' IST · '+data.scanned+' of '+data.watched+' public ship histories read.':'Refresh to check the monitored ships.'} {data.checked&&data.scanned<data.watched?'Earlier records retained for unavailable histories.':''}</p>
    </article>
   </div>
   {map(rows,focus)}
  </div>
  <article className="fi-card">
   <header><h3>Reported port calls · {formatDay(d.date)}</h3><span>All times IST · {d.completed-d.included} excluded</span></header>
   {rows.length>0&&<div className="fi-scroll"><table>
    <thead><tr>{['Ship & source','Passage','Baseline fuel','Green Route fuel','Potential saving','Details'].map(k=><th key={k}>{k}</th>)}</tr></thead>
    <tbody>{rows.map(v=><tr key={v.id}>
     <td><a href={v.source} rel="noreferrer" target="_blank">{v.ship} ↗</a><small>Skypace · IMO {v.imo}</small></td>
     <td>{v.origin} <ArrowRight size={12}/> {v.destination}<small>Left {stamp(v.departure)} · {v.event} {stamp(v.arrival)}</small></td>
     <td>{formatTonnes(v.baseline_t)}<small>{v.baseline_nm!=null&&num(v.baseline_nm,1)+' nm'}</small></td>
     <td>{formatTonnes(v.optimal_t)}<small>{v.optimal_nm!=null&&num(v.optimal_nm,1)+' nm'}</small></td>
     <td>{v.status==='included'?<><b>{formatTonnes(v.saved_t)}</b><small>{formatTonnes(v.co2_t)} CO₂</small></>:data.reasons[v.status]}</td>
     <td>{v.status==='included'&&rows.length>1&&<button aria-pressed={focus===v.id} onClick={()=>select(focus===v.id?'':v.id)}>{focus===v.id?'Show all':'Isolate on map'}</button>}
      <details><summary>Evidence</summary><small>Calls checked {stamp(v.checked)} IST{v.status==='timing'&&<><br/>{v.elapsed_hours} h between calls · {v.nominal_hours} h at 12 kn</>}{v.download&&<><br/>Weather retrieved {stamp(v.download)} IST<br/>{v.snapshot}</>}</small></details></td>
    </tr>)}</tbody>
   </table></div>}
   <details className="fi-method"><summary>How we calculate this estimate</summary>
    <p>We pair consecutive Indian ports in a ship’s published history. A departure and a reported arrival or mooring must both have happened. We skip schedules, intervening calls and conflicting records.</p>
    <p>Green Route uses <a href="https://datacatalog.worldbank.org/search/dataset/0037580/global-shipping-traffic-density" target="_blank" rel="noreferrer">commercial traffic density ↗</a> to estimate the baseline. Both routes use the same 12 knots through water and hourly <a href="https://open-meteo.com/en/docs/marine-weather-api" target="_blank" rel="noreferrer">Open-Meteo waves and currents ↗</a> and <a href="https://open-meteo.com/en/docs" target="_blank" rel="noreferrer">wind ↗</a>. These model values were retrieved after sailing. The case study uses earlier forecasts and can give a different result.</p>
    <p>Both routes must pass coastline checks and have weather coverage. We subtract total Green Route fuel from total baseline fuel and divide the difference by baseline fuel for the percentage. The recorded arrival groups the results by date. Waiting time and berth operations are excluded. Keep this sample separate from AIS daily totals.</p>
   </details>
  </article>
 </section>}
 </>
}
