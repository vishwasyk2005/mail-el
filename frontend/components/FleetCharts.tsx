'use client';

import {useId,useState} from 'react';
import {ChartNoAxesCombined,Cloud,Fuel,Leaf,Ship} from 'lucide-react';
import {fleetSeries,formatDay,formatTonnes,type FleetPlan} from '../lib/fleet';
import MoneySaved from './MoneySaved';

type Series=ReturnType<typeof fleetSeries>;
const num=(value:number)=>value.toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2});
const label=(date:string)=>formatDay(date).split(' ').slice(0,2).join(' ');

function Spark({values,bars,title}:{values:(number|null)[];bars?:boolean;title:string}){
 const id=useId().replace(/:/g,'');
 const actual=values.filter((v):v is number=>v!==null);
 if(!actual.length)return null;
 const floor=Math.min(0,...actual),range=Math.max(...actual)-floor||1;
 const pts=values.flatMap((v,i)=>v===null?[]:[[2+i*96/(values.length-1),31-(v-floor)/range*28]]);
 const path='M'+pts.map(p=>p.join(',')).join('L');
 return <svg viewBox="0 0 100 34" preserveAspectRatio="none" role="img" aria-label={title}>
  <title>{title}</title>
  <defs><linearGradient id={'mini'+id} x1="0" x2="0" y1="0" y2="1">
   <stop stopColor="currentColor" stopOpacity=".32"/><stop offset="1" stopColor="currentColor" stopOpacity="0"/>
  </linearGradient></defs>
  {bars?pts.map(([x,y])=><rect key={x} x={x-1.4} width={Math.min(5,75/values.length)} y={y} height={33-y} rx="1.1" fill="currentColor" opacity=".8"/>):
   <><path d={path+'V34H'+pts[0][0]+'Z'} fill={'url(#mini'+id+')'}/>
   <path d={path} stroke="currentColor" vectorEffect="non-scaling-stroke" strokeWidth="1.6" fill="none" strokeLinejoin="round"/></>}
 </svg>
}

export function ImpactStats({plan,series}:{plan:FleetPlan;series:Series}){
 const {fleet,lanes,available}=plan;
 return <div className="fo-stats">
  <article><div><Leaf/>Fleet fuel saving</div>
   <strong>{num(fleet.percent!)}<span>%</span></strong>
   <small>Routing only · fuel weighted</small>
   <Spark title="Running fuel saving percentage" values={series.map(d=>d.weighted)}/>
  </article>
  <article><div><Fuel/>Fuel saved</div>
   <strong>{num(fleet.saved)} <span>t</span></strong>
   <small>{num(fleet.baseline)} → {num(fleet.optimal)} t</small>
   <Spark title="Cumulative tonnes of fuel saved" values={series.map(d=>d.running)}/>
  </article>
  <article><div><Cloud/>CO₂ avoided</div>
   <strong>{num(fleet.co2)} <span>t</span></strong>
   <small>Across {lanes.length} routes</small>
   <Spark title="Daily estimated tonnes of CO₂ avoided" values={series.map(d=>d.co2)} bars/>
  </article>
  <article><div><Ship/>Trips assessed</div>
   <strong>{fleet.count} <span>/ {available}</span></strong>
   <small>{fleet.ships} ships · {available-fleet.count} excluded</small>
   <Spark title="Number of assessed arrivals by day" values={series.map(d=>d.count||null)} bars/>
  </article>
  <MoneySaved view="planner" tonnes={fleet.count?fleet.saved:null}
   scope={fleet.count+' assessed trips from '+formatDay(plan.start)+' to '+formatDay(plan.end)+'. All use the same container ship at 12 knots.'}/>
 </div>
}

export function SavingsChart({series,inspect}:{series:Series;inspect:(day:string,id:string)=>void}){
 const [daily,setDaily]=useState(false);
 const [over,hover]=useState<number|null>(null);
 const id=useId().replace(/:/g,'');
 const values=series.map(d=>daily?d.daily:d.running);
 const max=Math.max(...values.map(v=>v??0),0);
 const ceiling=Math.max(.1,Math.ceil(max*(max<5?10:1))/(max<5?10:1));
 const x=(i:number)=>100*(i+.5)/values.length;
 const y=(v:number)=>100-96*v/ceiling;
 const marks=values.flatMap((v,i)=>v===null?[]:[{x:x(i),y:y(v)}]);
 const line=marks.length?'M'+marks.map(d=>[d.x,d.y].join(',')).join('L'):'';
 const cursor=over!==null&&series[over]?series[over]:null;
 const active=cursor?over!:values.length-1;
 const tick=Math.ceil(series.length/6);
 return <article className="fi-card fo-chart">
  <header><h3><ChartNoAxesCombined/>Fuel savings</h3><div className="fi-toggle" role="group" aria-label="Fuel chart view">
   <button aria-pressed={!daily} onClick={()=>setDaily(false)}>Cumulative</button>
   <button aria-pressed={daily} onClick={()=>setDaily(true)}>Daily</button>
  </div></header>
  <small>{daily?'Estimated tonnes saved by arrival day':'Running total in tonnes for assessed trips'}</small>
  <div className="fo-plot" onMouseLeave={()=>hover(null)}>
   {[0,.5,1].map(n=><div className="fo-guide" style={{top:y(ceiling*n)+'%'}} key={n}><span>{+(ceiling*n).toFixed(2)}</span></div>)}
   {!daily&&line&&<svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
    <defs><linearGradient id={'chart'+id} x1="0" x2="0" y1="0" y2="1"><stop stopColor="#53e2bd" stopOpacity=".28"/><stop offset="1" stopColor="#53e2bd" stopOpacity="0"/></linearGradient></defs>
    <path d={line+'V100H'+marks[0].x+'Z'} fill={'url(#chart'+id+')'}/>
    <path d={line} fill="none" stroke="var(--optimal, #67edc1)" strokeWidth="2" strokeLinejoin="round" vectorEffect="non-scaling-stroke"/>
   </svg>}
   {series.map((s,i)=>{
    const value=values[i];
    const txt=formatDay(s.date)+' · '+(s.known?formatTonnes(s.daily)+' saved · '+s.count+' trips':'No assessed trips');
    return <button key={s.date} aria-label={txt+' · View day'} onFocus={()=>hover(i)} onBlur={()=>hover(null)}
     onMouseEnter={()=>hover(i)} onClick={()=>{hover(null);inspect(s.date,'')}} className={i===active?'fo-active':''}>
     {daily?<i className={'fo-bar'+(!s.known?' blank':'')} style={{height:value===null?'3px':Math.max(2,100-y(value))+'%'}}/>:
      value!==null&&<i className={'fo-dot'+(!s.known?' blank':'')} style={{top:y(value)+'%'}}/>}
     {(i===0||i===series.length-1||i%tick===0&&i<series.length-1-tick/2)&&<span>{label(s.date)}</span>}
    </button>
   })}
   {cursor&&<div className="fo-tip" style={{left:'clamp(76px,'+x(active)+'%,100% - 76px)'}}>
    <strong>{label(cursor.date)} · {cursor.count} {cursor.count===1?'trip':'trips'}</strong>
    <small>{cursor.known?formatTonnes(cursor.daily)+' saved':'No estimate this day'}</small>
    {!daily&&cursor.running!==null&&<small>{formatTonnes(cursor.running)} to date</small>}
   </div>}
  </div>
  <small>Choose a day for its report. Grey marks mean no assessed trips.</small>
 </article>
}
