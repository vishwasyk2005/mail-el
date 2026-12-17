import {num} from '../lib/types';

const fields=[
 ['Wave height','mean_wave_height','m'],
 ['Wave period','mean_wave_period','s'],
 ['Ocean-current speed','mean_current_speed_ms','m/s'],
 ['Helpful current push along the route','mean_current_knots','kn'],
 ['Wind speed','mean_wind_speed_ms','m/s'],
] as const;

export default function RouteEnvironmentComparison({baseline,optimal}:{baseline:any;optimal:any}){
 const olderResult=[baseline,optimal].some(path=>path&&(
  !Object.prototype.hasOwnProperty.call(path,'mean_wave_period')||
  !Object.prototype.hasOwnProperty.call(path,'mean_current_speed_ms')));
 return <section className="route-environment" aria-label="Wave current and wind comparison">
  <div className="panel-heading"><span>OCEAN CONDITIONS</span><span>VOYAGE AVERAGES</span></div>
  <table>
   <thead><tr><th scope="col">Data</th><th scope="col">Baseline</th><th scope="col">Optimal</th></tr></thead>
   <tbody>{fields.map(([label,key,unit])=><tr key={key}>
    <th scope="row">{label}</th>
    {[baseline,optimal].map((path,index)=><td key={index}>{num(path?.[key],3)}{typeof path?.[key]==='number'&&Number.isFinite(path[key])&&<small> {unit}</small>}</td>)}
   </tr>)}</tbody>
  </table>
  <p>Currents show the water’s speed. Helpful current push is the part along the ship’s course: positive helps, negative opposes.</p>
  <p>Values are distance-weighted averages over available forecasts. {baseline?.peak_engine_kw!=null
    ?'Wave period affects the hull response on each segment.'
    :'This calculation uses wave period for context only.'}</p>
  {olderResult&&<p className="route-environment-refresh">This saved calculation lacks some ocean-condition values. Recalculate the passage to fill them.</p>}
  <small>— means data unavailable.</small>
 </section>;
}
