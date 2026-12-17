export type Point = [number,number];
export type Day = {
 mdo_saved_t?:number|null; mgo_saved_t?:number|null;
 date:string; ships:number; reports:number; completed:number; included:number; pending:number;
 baseline_t:number|null; optimal_t:number|null; saved_t:number|null; co2_t:number|null; percent:number|null;
};
export type Passage = {
 id:string; ship:string; mmsi:string; origin:string; destination:string; departure:string; arrival:string;
 reports:number; kind:string|null; profile:string|null; status:string; sources:string[];
 baseline_t?:number; optimal_t?:number; saved_t?:number; co2_t?:number;
 baseline_path?:Point[]; optimal_path?:Point[]; snapshot?:string; download?:string;
};
export type Fleet = {
 day:string; today:string; latest_day:string|null; latest:string|null; ports:number; source_count:number;
 daily:Day[]; voyages:Passage[]; reasons:Record<string,string>; running:boolean; pending:number;
 cells:[number,number,number][]; nearby:number; near_ports:[string,number][];
 port_calls:{date:string;ports:number;calls:number|null;leaders:[string,number][]}[];
};
type WindBurn={unassisted:number;single:number;twin:number;single_low:number;twin_low:number};
type WindReplay={
 version:string; snapshot:string; restored:boolean; download:string;
 baseline:WindBurn; optimal:WindBurn;
};
export type PortPair = Omit<Passage,'mmsi'|'kind'|'sources'|'reports'> & {
 origin_id:string; destination_id:string; elapsed_hours?:number; nominal_hours?:number;
 imo:string; source:string; checked:string; event:'arrived'|'moored'; baseline_nm?:number; optimal_nm?:number;
 wind_assist?:WindReplay;
 path_search?:{paths:number;shared:number;tested:number;extra_t:number;prior_t:number;matched:boolean};
};
export type PortPairReport = {
 daily:Day[]; voyages:PortPair[]; reasons:Record<string,string>; checked:string|null;
 watched:number; scanned:number; running:boolean; progress:string;
};
export function portPairCsv(days:Day[]) {
 const fields:(keyof Day)[]=['date','completed','included','baseline_t','optimal_t','saved_t','co2_t','percent'];
 return ['arrival_date_ist,reported_port_pairs,assessed_pairs,estimated_baseline_t,estimated_optimal_t,potential_fuel_saved_t,potential_co2_avoided_t,weighted_saving_pct,scenario',
 ...days.map(d=>fields.map(k=>d[k]??'').join(',')+',port-call sample / modelled routes / container ship / 12 kn / retrospective weather')].join('\r\n');
}
export function shiftDay(day:string,delta:number) {
 const d=new Date(day+'T00:00:00Z');
 d.setUTCDate(d.getUTCDate()+delta);
 return d.toISOString().slice(0,10);
}
export function istDate(utc:string) {
 return new Date(new Date(utc).getTime()+19800000).toISOString().slice(0,10);
}
export function formatDay(value:string) {
 return new Date(value+'T00:00:00Z').toLocaleDateString('en-IN',{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'});
}
export function formatTonnes(n?:number|null) {
 if(n==null)return '—';
 if(n===0)return '0 t';
 const kg=Math.abs(n)<1;
 return (n*(kg?1000:1)).toLocaleString('en-IN',{maximumFractionDigits:kg?2:3})+(kg?' kg':' t');
}
export function dailyCsv(days:Day[]) {
 const fields:(keyof Day)[]=['date','reports','ships','completed','included','pending','baseline_t','optimal_t','saved_t','co2_t','percent'];
 return ['arrival_date_ist,regional_reports,regional_ships,domestic_voyages,modelled_voyages,pending,baseline_t,optimal_t,potential_fuel_saved_t,potential_co2_avoided_t,weighted_saving_pct',
 ...days.map(d=>fields.map(k=>d[k]??'').join(','))].join('\r\n');
}

// All percentages use the corresponding sum of baseline fuel. Never average trip percentages.
export type Priority='repeat'|'total';
export type AssessedPair=PortPair & {baseline_t:number;optimal_t:number;saved_t:number;co2_t:number};
function assessed(row:PortPair):row is AssessedPair {
 return row.status==='included' && [row.baseline_t,row.optimal_t,row.saved_t,row.co2_t].every(Number.isFinite)
   && (row.baseline_t??0)>0 && (row.optimal_t??0)>0;
}
function totals(rows:AssessedPair[]){
 const baseline=rows.reduce((sum,v)=>sum+v.baseline_t,0);
 const optimal=rows.reduce((sum,v)=>sum+v.optimal_t,0);
 const saved=rows.reduce((sum,v)=>sum+v.saved_t,0);
 const co2=rows.reduce((sum,v)=>sum+v.co2_t,0);
 return {baseline,optimal,saved,co2,count:rows.length,ships:new Set(rows.map(v=>v.imo)).size,
         percent:baseline>0?100*saved/baseline:null};
}
function laneKey(row:PortPair){return JSON.stringify([row.origin_id,row.destination_id])}
function rankLanes(rows:AssessedPair[],priority:Priority){
 const groups=new Map<string,AssessedPair[]>();
 for(const row of rows){
  const id=laneKey(row);
  if(!groups.has(id))groups.set(id,[]);
  groups.get(id)!.push(row);
 }
 return Array.from(groups,([id,trips])=>{
  trips.sort((a,b)=>Date.parse(b.arrival)-Date.parse(a.arrival)||a.id.localeCompare(b.id));
  const best=trips.reduce((a,b)=>a.saved_t>=b.saved_t?a:b);
  const rest=totals(trips.filter(v=>v.id!==best.id));
  const full=totals(trips);
  const score=priority==='repeat'?rest.saved:full.saved;
  return {id,trips,best,rest,full,score,origin:best.origin,destination:best.destination,
          originId:best.origin_id,destinationId:best.destination_id};
 }).sort((a,b)=>b.score-a.score||b.full.count-a.full.count||a.id.localeCompare(b.id));
}
export type FleetLane=ReturnType<typeof rankLanes>[number];

export function pathSearchSummary(lanes:FleetLane[]){
 const trips=lanes.flatMap(l=>l.trips);
 const reports=trips.flatMap(t=>t.path_search?[t.path_search]:[]);
 if(!reports.length)return null;
 const extra=reports.reduce((sum,r)=>sum+r.extra_t,0);
 const fleet=totals(trips);
 return {
  checked:reports.length, improved:reports.filter(r=>r.extra_t>0).length,
  paths:reports.reduce((sum,r)=>sum+r.paths,0),
  shared:reports.reduce((sum,r)=>sum+r.shared,0),
  restored:reports.filter(r=>!r.matched).length,
  extra,previousPct:fleet.baseline>0?100*(fleet.saved-extra)/fleet.baseline:null
 };
}

/** A separate retrofit study. Never discard an unfavourable voyage or change the route KPI. */
export function windSummary(lanes:FleetLane[]){
 const trips=lanes.flatMap(l=>l.trips);
 const replays:WindReplay[]=[];
 const fields = ['unassisted','single','twin','single_low','twin_low'] as const;
 for(const t of trips){
  const w=t.wind_assist;
  if(w?.version!=='rotor-1'||!w.baseline||!w.optimal)continue;
  if(!fields.every(k=>[w.baseline[k],w.optimal[k]].every(v=>Number.isFinite(v)&&v>0)))continue;
  if(Math.abs(w.baseline.unassisted-t.baseline_t)>.0001||Math.abs(w.optimal.unassisted-t.optimal_t)>.0001)continue;
  replays.push(w);
 }
 const coverage={count:replays.length,total:trips.length,restored:replays.filter(r=>r.restored).length};
 if(!trips.length||replays.length!==trips.length)return {...coverage,results:null};
 const sum=(side:'baseline'|'optimal',key:keyof WindBurn)=>replays.reduce((acc,v)=>acc+v[side][key],0);
 const base=sum('baseline','unassisted'),green=sum('optimal','unassisted');
 function scenario(key:'single'|'twin',low:'single_low'|'twin_low'){
  const fitted=sum('baseline',key),fuel=sum('optimal',key);
  return {fitted,fuel,additional:green-fuel,saved:base-fuel,percent:100*(base-fuel)/base,
   routing:100*(fitted-fuel)/fitted,lowerLift:100*(base-sum('optimal',low))/base};
 }
 return {...coverage,results:{base,green,single:scenario('single','single_low'),twin:scenario('twin','twin_low')}};
}
function shortlist(lanes:FleetLane[],limit:number){
 return lanes.filter(l=>l.score>0 && l.full.saved>0).slice(0,Math.max(0,limit));
}

export function fleetPlan(voyages:PortPair[],end:string,days:number,limit:number,priority:Priority){
 const start=shiftDay(end,1-days);
 const sample=[...new Map(voyages.filter(v=>{
  const day=istDate(v.arrival);
  return day>=start&&day<=end;
 }).map(v=>[v.id,v])).values()];
 const valid=sample.filter(assessed);
 const fleet=totals(valid);
 const lanes=rankLanes(valid,priority);
 const chosen=shortlist(lanes,limit);
 const pilot=totals(chosen.flatMap(l=>l.trips));
 const stress=totals(chosen.flatMap(l=>l.trips.filter(t=>t.id!==l.best.id)));
 // Freeze the shortlist before looking at the later departures. Skip voyages
 // spanning the split so that they cannot contribute to either side of the check.
 const split=shiftDay(start,Math.floor(days*2/3));
 const earlier=valid.filter(v=>istDate(v.arrival)<split);
 const later=valid.filter(v=>istDate(v.departure)>=split);
 const earlierPicks=shortlist(rankLanes(earlier,priority),limit);
 const keys=new Set(earlierPicks.map(l=>l.id));
 const followup=later.filter(v=>keys.has(laneKey(v)));
 return {start,end,priority,limit,lanes,chosen,fleet,pilot,stress,available:sample.length,
  fleetReduction:fleet.baseline>0?100*pilot.saved/fleet.baseline:null,
  share:fleet.saved>0?100*pilot.saved/fleet.saved:null,
  check:{split,earlierPicks,earlier:earlier.length,later:totals(later),matched:totals(followup),
         repeated:new Set(followup.map(laneKey)).size,spanning:valid.length-earlier.length-later.length}};
}

export type FleetPlan=ReturnType<typeof fleetPlan>;
export function planCsv(plan:FleetPlan){
 const fields=['start_ist','end_ist','ranking','max_routes','selected','origin','destination','passages','ships',
   'baseline_t','green_t','potential_saved_t','weighted_pct','potential_co2_t','saved_without_best_trip_t','scenario'];
 const rows=plan.lanes.map(l=>[plan.start,plan.end,plan.priority,plan.limit,plan.chosen.includes(l)?'yes':'no',
   l.origin,l.destination,l.full.count,l.full.ships,l.full.baseline,l.full.optimal,l.full.saved,l.full.percent,
   l.full.co2,l.rest.count?l.rest.saved:'','Port-call sample / simulated container ship / 12 kn / past model weather']);
 const quote=(value:unknown)=>'"'+String(value).replaceAll('"','""')+'"';
 return [fields.join(','),...rows.map(row=>row.map(quote).join(','))].join('\r\n');
}

// Each dot represents an assessed arrival day. Running values use only known trips.
export function fleetSeries(days:Day[]){
 let saved=0,baseline=0;
 return days.map(day=>{
  const known=day.included>0&&day.saved_t!==null&&day.baseline_t!==null;
  if(known){saved+=day.saved_t!;baseline+=day.baseline_t!}
  return {date:day.date,count:day.included,known,daily:known?day.saved_t:null,
   co2:known?day.co2_t:null,running:baseline>0?saved:null,weighted:baseline>0?100*saved/baseline:null};
 });
}

