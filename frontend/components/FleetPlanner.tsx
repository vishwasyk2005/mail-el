'use client';

import {useEffect,useMemo,useRef,useState,type ReactNode} from 'react';
import {ArrowRight,ArrowUpRight,CalendarDays,Check,ChevronRight,CircleHelp,Download,FlaskConical,ListOrdered,Route,Search,ShieldCheck,Target,X} from 'lucide-react';
import {fleetPlan,fleetSeries,formatDay,formatTonnes,istDate,pathSearchSummary,planCsv,shiftDay,type FleetLane,type PortPairReport,type Priority} from '../lib/fleet';
import FleetNetwork from './FleetNetwork';
import {ImpactStats,SavingsChart} from './FleetCharts';

const pct=(x:number|null)=>x===null?'—':x.toFixed(2)+'%';
const width=(n:number,max:number)=>Math.max(0,Math.min(100,max>0?n/max*100:0))+'%';
export type OpenRoute=(origin:string,destination:string)=>void;
export type FleetHeading=(actions?:ReactNode,period?:ReactNode)=>ReactNode;

type Inspect=(day:string,id:string)=>void;
function Evidence({lane,openRoute,inspect}:{lane:FleetLane;openRoute?:OpenRoute;inspect:Inspect}){
 const {full,trips,best,rest}=lane;
 return <article className="fi-card fp-evidence">
  <header><span className="fi-label">Route details</span><span>{full.ships} {full.ships===1?'ship':'ships'} · {full.count} {full.count===1?'trip':'trips'}</span></header>
  <h3 id="trip-heading">{lane.origin} → {lane.destination}</h3>
  <div className="fp-figures">
   <div><strong>{pct(full.percent)}</strong><small>Route saving</small></div>
   <div><strong>{formatTonnes(full.saved)}</strong><small>Fuel saved</small></div>
   <div><strong>{formatTonnes(full.co2)}</strong><small>CO₂ avoided</small></div>
  </div>
  <p>Baseline <b>{formatTonnes(full.baseline)}</b> · Green Route <b>{formatTonnes(full.optimal)}</b></p>
  <div className="fp-note">{rest.count?<>After removing the best sailing, <b>{formatTonnes(rest.saved)}</b> of potential savings remain across {rest.count} other {rest.count===1?'trip':'trips'}.</>:
   'Only one sailing was assessed. We need another trip to check whether the saving repeats.'}</div>
  <div className="fp-trip-title"><span>Arrival · IST</span><span>Fuel saved · select to inspect</span></div>
  <div className="fp-trips">
   {trips.map(t=><button key={t.id} title={'Open the daily report for '+t.ship} onClick={()=>inspect(istDate(t.arrival),t.id)}>
    <span>{formatDay(istDate(t.arrival)).split(' ').slice(0,2).join(' ')}<small>{t.ship}</small>
      {t.path_search&&<small>{t.path_search.paths} paths · {t.path_search.extra_t>0?formatTonnes(t.path_search.extra_t)+' extra saved':'Original plan kept'}</small>}
    </span>
    <span className="fp-meter"><i style={{width:width(t.saved_t,best.saved_t)}}/></span>
    <span>{formatTonnes(t.saved_t)}<small>{pct(100*t.saved_t/t.baseline_t)}</small></span><ArrowUpRight size={13}/>
   </button>)}
  </div>
  <div className="fi-row">
   <button className="fi-cta" disabled={!openRoute} onClick={()=>openRoute?.(lane.originId,lane.destinationId)}><Route size={15}/>Plan in Green Route <ArrowRight size={14}/></button>
  </div>
  <small>Opens these ports with the container ship at 12 kn. A new departure uses current forecasts and may give a different saving.</small>
 </article>
}


type Props={data:PortPairReport;tools:ReactNode;openRoute?:OpenRoute;inspect:Inspect;heading:FleetHeading};
export default function FleetPlanner({data,tools,openRoute,inspect,heading}:Props){
 const [period,setPeriod]=useState(30);
 const [limit,setLimit]=useState(3);
 const [priority,setPriority]=useState<Priority>('repeat');
 const [selected,setSelected]=useState('');
 const [query,search]=useState('');
 const [searching,showSearch]=useState(false);
 const board=useRef<HTMLDivElement>(null);
 const modal=useRef<HTMLDialogElement>(null);
 const end=data.daily[data.daily.length-1].date;
 const plan=useMemo(()=>fleetPlan(data.voyages,end,period,limit,priority),[data,end,period,limit,priority]);
 const series=useMemo(()=>fleetSeries(data.daily.slice(-period)),[data,period]);
 const {fleet,pilot,lanes,chosen,stress,check}=plan;
 const searchStats=useMemo(()=>pathSearchSummary(lanes),[lanes]);
 const active=lanes.find(l=>l.id===selected)??lanes[0];
 const csv=useMemo(()=>'data:text/csv;charset=utf-8,'+encodeURIComponent(planCsv(plan)),[plan]);
 const repeat=priority==='repeat';
 const maxScore=lanes[0]?.score||0;
 const visible=lanes.filter(l=>(l.origin+' '+l.destination).toLowerCase().includes(query.trim().toLowerCase()));
 const lookup=(id:string)=>{
  search('');showSearch(false);setSelected(id);
  requestAnimationFrame(()=>board.current?.querySelector('.fp-list [aria-pressed="true"]')?.scrollIntoView({block:'nearest'}));
 };
 const seeChoice=(id:string)=>{
  lookup(id);
  board.current?.scrollIntoView({block:'center'});
 };
 const changeRank=(p:Priority)=>{setPriority(p);lookup('')};
 const showTrips=()=>modal.current?.showModal();
 const handoff=openRoute&&active?()=>{modal.current?.close();openRoute(active.originId,active.destinationId)}:undefined;
 useEffect(()=>{
  if(!active)modal.current?.close();
 },[active]);
 return <>
  {heading(<>{!!lanes.length&&<a href={csv} download={'fleet-plan-'+period+'d-'+end+'.csv'}><Download size={15}/>Export plan</a>}{tools}</>,
   <div className="fo-period">
    <span><CalendarDays size={14}/>{formatDay(plan.start)} – {formatDay(end)} IST</span>
    <div className="fi-toggle" role="group" aria-label="Arrival period">
     {[7,14,30].map(n=><button key={n} aria-label={n+' days'} aria-pressed={n===period} onClick={()=>{setPeriod(n);lookup('')}}>{n}D</button>)}
    </div>
   </div>)}
  <section className="fleet fi-ports fp">
   {!active?<article className="fi-card"><h3>No assessed passages in this period</h3><p>{plan.available} port pairs found. Try a longer period or refresh port calls. Savings are unknown.</p></article>:
   <>
    <ImpactStats plan={plan} series={series}/>
    {searchStats&&<details className="fi-card fp-paths">
     <summary>Wider route search · {searchStats.paths.toLocaleString('en-IN')} path evaluations · {searchStats.improved} of {searchStats.checked} trips improved</summary>
     <p>The wider search saved an additional <b>{formatTonnes(searchStats.extra)}</b>. Across all {fleet.count} assessed trips the estimate went from <b>{pct(searchStats.previousPct)}</b> to <b>{pct(fleet.percent)}</b>. The original baseline, 12 kn speed and departure time stayed fixed for each trip.</p>
     <p>These are modelled paths between reported port calls. The planner checks alternatives from similar trips and combines detours around adverse conditions. Each eligible path counts once per trip, including the original choices. Only the selected path contributes to fuel totals.</p>
     {searchStats.restored>0&&<p>For {searchStats.restored} trips the weather archive differed from the original snapshot. Their original fuel totals remain in the calculation.</p>}
    </details>}
    <div className="fo-board" ref={board}>
     <FleetNetwork key={period} lanes={lanes} chosen={chosen} active={active} choose={lookup} details={showTrips} plan={handoff}/>
     <article className="fi-card fp-rank">
      <header><h3><ListOrdered/>Route priorities <span>{lanes.length}</span></h3>
       <button className="fo-search" aria-label={searching?'Close route search':'Search routes'} aria-expanded={searching} onClick={()=>{showSearch(!searching);search('')}}>{searching?<X/>:<Search/>}</button>
      </header>
      {searching?<label className="fo-find"><Search size={14}/><input autoFocus aria-label="Find by port name" placeholder="Find a port…" value={query} onChange={e=>search(e.target.value)} onKeyDown={e=>{if(e.key==='Escape'){showSearch(false);search('')}}}/></label>:
       <div className="fi-toggle" role="group" aria-label="Route ranking">
        <button aria-pressed={repeat} onClick={()=>changeRank('repeat')}>Repeat savings</button>
        <button aria-pressed={!repeat} onClick={()=>changeRank('total')}>Total fuel saved</button>
       </div>}
      <div className="fp-columns"><span>Route · trips</span><span>{repeat?'Without best trip':'All trips'}</span></div>
      <div className="fp-list">
       {!visible.length&&<p>No matching ports. <button onClick={()=>search('')}>Show all routes</button></p>}
       {visible.map(l=><button key={l.id} aria-pressed={l===active} onClick={()=>{setSelected(l.id);if(window.matchMedia('(max-width: 900px)').matches)board.current?.scrollIntoView({block:'start'})}}>
        <span className="fp-index">{String(lanes.indexOf(l)+1).padStart(2,'0')}</span>
        <span className="fp-name"><strong>{l.origin} → {l.destination}</strong>
         <small>{l.full.count} {l.full.count===1?'trip':'trips'} · {pct(l.full.percent)} overall {chosen.includes(l)&&<b><Check size={11}/> Pilot</b>}</small>
        </span>
        <span className="fp-score">{repeat&&!l.rest.count?'One trip':formatTonnes(l.score)}
         <span className="fp-meter"><i style={{width:width(l.score,maxScore)}}/></span>
        </span>
        <ChevronRight size={15}/>
       </button>)}
      </div>
      <small className="fo-rule"><CircleHelp size={14}/>{repeat?'Removes the best trip per route to test repeat savings.':'Ranks by total fuel saved, including single trips.'}</small>
     </article>
    </div>
    <div className="fo-analysis">
     <SavingsChart key={period} series={series} inspect={inspect}/>
     <article className="fi-card fp-pilot">
      <header><h3><Target/>Pilot plan</h3>
       <label>Up to <select aria-label="Maximum pilot routes" value={limit} onChange={e=>setLimit(+e.target.value)}>
        {[1,2,3,4,5].map(n=><option key={n} value={n}>{n} {n===1?'route':'routes'}</option>)}
       </select></label>
      </header>
      {chosen.length?<><div className="fo-outcome" aria-live="polite">
       <div className="fo-ring">
        <svg viewBox="0 0 100 100" aria-hidden="true"><circle cx="50" cy="50" r="44" stroke="var(--fi-line)"/>
         <circle cx="50" cy="50" r="44" pathLength="100" strokeDasharray={Math.min(100,Math.max(plan.share??0,0))+' 100'} transform="rotate(-90 50 50)" stroke="var(--fi-teal)" strokeLinecap="round"/>
        </svg>
        <strong>{pct(plan.share)}</strong><small>of savings</small>
       </div>
       <div><strong>{formatTonnes(pilot.saved)}</strong>
        <small>Fuel saved on {chosen.length} {chosen.length===1?'route':'routes'} · {pilot.count} trips</small>
        <span><b>{pct(plan.fleetReduction)}</b> less fuel across the fleet sample</span>
       </div>
      </div>
      <div className="fo-picks">{chosen.map(l=><button key={l.id} onClick={()=>seeChoice(l.id)}><Check size={13}/>{l.origin} → {l.destination}<ArrowUpRight size={12}/></button>)}</div>
      <small>{stress.count?'Without the best trip on each selected route, '+formatTonnes(stress.saved)+' remain.':'No repeat trips to check.'}</small>
      </>:<p>No qualifying routes. Try a longer period or compare total fuel saved.</p>}
     </article>
    </div>
   <article className="fi-card fp-check">
    <header><h3><FlaskConical size={16}/> Later voyages</h3><span>Historical check</span></header>
    <div className="fp-split">
     <div><span className="fi-label">Choose · arrivals through {formatDay(shiftDay(check.split,-1))}</span>
      <p>{check.earlierPicks.length?'Using just the first '+check.earlier+' arrivals, the planner picked these routes.':'Too few qualifying early trips to build a shortlist.'}</p>
      {check.earlierPicks.map(l=><button key={l.id} onClick={()=>seeChoice(l.id)}>{l.origin} → {l.destination} <ArrowUpRight size={13}/></button>)}
     </div>
     <div><span className="fi-label">Check · departures from {formatDay(check.split)}</span>
      {check.matched.count?<><p><b>{check.repeated} of {check.earlierPicks.length}</b> shortlisted routes appeared again. On those {check.matched.count} later trips, the model saved <b>{formatTonnes(check.matched.saved)} ({pct(check.matched.percent)})</b>.</p>
       <small>All {check.later.count} later trips together saved {formatTonnes(check.later.saved)} ({pct(check.later.percent)}).</small></>:
       <p>No later departures matched an earlier pick. There is no repeat estimate for this period.</p>}
     </div>
    </div>
    <small>Trips spanning the split are left out ({check.spanning}). Weather was retrieved after sailing, so this checks past model results only.</small>
   </article>
   <details className="fi-card"><summary>Why the fleet percentage differs from a single trip</summary>
    <p>We divide total fuel saved by all assessed baseline fuel. Here, {formatTonnes(fleet.saved)} divided by {formatTonnes(fleet.baseline)} gives {pct(fleet.percent)}. Larger fuel users carry more weight. Each ship’s direction matters, so the return route is ranked separately.</p>
    <p>The pilot assumes all other routes stay on the baseline. Its total includes all assessed sailings on the selected routes, even when the ranking excludes the best trip. The sample can change as new port calls arrive. Choose a sailing to see its source, or open Port calls to see exclusions.</p>
   </details>

    <dialog className="fo-dialog fleet-dialog" ref={modal} aria-labelledby="trip-heading" onClick={e=>{if(e.target===e.currentTarget)modal.current?.close()}}>
     <button className="fo-close" aria-label="Close route details" onClick={()=>modal.current?.close()}><X size={18}/></button>
     <Evidence key={active.id} lane={active} openRoute={openRoute} inspect={(date,id)=>{modal.current?.close();inspect(date,id)}}/>
    </dialog>
   </>}
   <div className="fp-context">
    <span><ShieldCheck size={15}/> {data.scanned}/{data.watched} ship histories read{data.checked?' · '+formatDay(istDate(data.checked)):''}</span>
    <span>Estimates use reported port calls, a reference container ship and past weather. Actual fuel use is unknown.</span>
   </div>
  </section>
 </>;
}
