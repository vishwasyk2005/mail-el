import {useState} from 'react';
import {CalendarClock} from 'lucide-react';
import {num,sourceTimeLabel} from '../lib/types';

type Goal = {coast:string;low_pct:number;high_pct:number};
type Slot = {
 delay_hours:number;departure:string;arrival:string;arrival_change_hours:number;
 covered_paths:number;baseline_t:number;underway_t:number;waiting_t:number|null;
 saved_t:number;route_saved_t:number;timing_saved_t:number;route_pct:number;combined_pct:number;
};
type WindowResult = {
 window_hours:number;speed_knots:number;waiting_fuel_tpd:number|null;
 options:Slot[];best:Slot|null;skipped_hours:number[];checked_paths:number;
};

export default function DepartureWindow({goal,plan,scheduled,choose}:{
 goal?:Goal|null;plan?:WindowResult|null;scheduled:number|null;choose:(value:string)=>void
}){
 const [filled,setFilled]=useState(false);
 if(!goal&&!plan)return null;
 const best=plan?.best;
 const status=(pct:number)=>!goal?'':pct<goal.low_pct?'Below target':pct>goal.high_pct?'Above target':'In target range';
 const excluded=plan?.waiting_fuel_tpd==null;
 return <section className="departure-options" aria-label="Fuel target and departure options">
  {goal&&<div className="departure-goal">
   <span>{goal.coast} coast target <b>{goal.low_pct}–{goal.high_pct}%</b></span>
   <span>{scheduled==null?'Unverified':status(scheduled)}</span>
  </div>}
  {plan&&<><h4><CalendarClock size={14}/>Departure options · {num(plan.speed_knots,2)} kn</h4>
   {scheduled==null||!best?<p>More forecast coverage is needed to compare departure times.</p>:<>
    {best.delay_hours>0?<><strong>{num(best.combined_pct,2)}% <small>route and timing</small></strong>
     <p>Leave {best.delay_hours} h later on {sourceTimeLabel(best.departure)}. The estimate saves {num(best.saved_t,3)} t against the original baseline{goal?' ('+status(best.combined_pct).toLowerCase()+')':''}.</p>
     <p>At that departure the route alone saves {num(best.route_pct,2)}% ({num(best.route_saved_t,3)} t). Changing the departure accounts for {num(best.timing_saved_t,3)} t.</p>
     <p>Arrival {sourceTimeLabel(best.arrival)} · {num(Math.abs(best.arrival_change_hours),1)} h {best.arrival_change_hours>=0?'later':'earlier'} than the original baseline.</p>
     <button type="button" onClick={()=>{choose(best.departure);setFilled(true)}}>Use this time in the planner</button>
     {filled&&<p role="status">Select Optimize passage to recalculate both routes and update the map.</p>}
    </>:<p>{plan.options.length===1?'No later time had enough forecast coverage.':'The selected departure uses the least fuel among the times checked.'}</p>}
    <p className="departure-caveat">{excluded?'Underway fuel only. Fuel used while waiting is excluded.':`Waiting fuel is included at ${num(plan.waiting_fuel_tpd,2)} t/day.`} The map and mission totals use the original departure.</p>
    <details><summary>Compare {plan.options.length} covered departure times</summary>
     <table><thead><tr><th>Delay</th><th>Route only</th><th>With timing</th></tr></thead>
     <tbody>{plan.options.map(row=><tr key={row.delay_hours} className={row.delay_hours===best.delay_hours?'best-slot':''}>
      <td>{row.delay_hours? '+'+row.delay_hours+' h':'Original'}</td>
      <td>{num(row.route_pct,2)}%</td><td>{num(row.combined_pct,2)}%</td>
     </tr>)}</tbody></table>
     <p>Every 6 h for {plan.window_hours} h, using up to {plan.checked_paths} checked paths. Route only compares departures at the same time. With timing compares against the original baseline.</p>
    </details>
    {plan.skipped_hours.length>0&&<p>{plan.skipped_hours.length} later departures excluded for missing forecasts or infeasible passage.</p>}
   </>}
  </>}
 </section>;
}
