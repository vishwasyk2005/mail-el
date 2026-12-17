'use client';
import {useState} from 'react';
import {ArrowRight,Download} from 'lucide-react';
import caseData from '../lib/chennai-replay.json';
import MoneySaved from './MoneySaved';

const {voyage,baseline,optimal}=caseData;
const toXY=([lon,lat]:number[])=>[(lon-78.7)*68,(18.55-lat)*71];
const line=(points:number[][])=>'M'+points.map(p=>toXY(p).map(n=>n.toFixed(2)).join(',')).join('L');
const when=(stamp:string)=>new Date(stamp).toLocaleString('en-GB',{day:'numeric',month:'short',timeZone:'Asia/Kolkata',hour:'2-digit',minute:'2-digit',hour12:false});
const fuelSaved=baseline.fuel_t-optimal.fuel_t;
const percent=fuelSaved/baseline.fuel_t*100;
const metrics=[
 ['Fuel used','t',baseline.fuel_t,optimal.fuel_t,3],
 ['Distance','nm',baseline.nm,optimal.nm,2],
 ['Time at sea','h',baseline.hours,optimal.hours,2],
 ['Current along course','kn',baseline.current_kn,optimal.current_kn,2],
 ['Wave height','m',baseline.wave_m,optimal.wave_m,2],
 ['Wind speed','m/s',baseline.wind_ms,optimal.wind_ms,2],
 ['Forecast coverage','%',baseline.coverage,optimal.coverage,0],
] as const;

function PassageMap(){
 const [layer,choose]=useState('Both');
 return <article className="fi-card fi-map vc-map">
  <header><h3>Modelled routes</h3><div className="fi-toggle">{['Both','Baseline','Green Route'].map(mode=><button key={mode} aria-pressed={layer===mode} onClick={()=>choose(mode)}>{mode}</button>)}</div></header>
  <svg role="img" aria-label="Estimated baseline and Green Route along the coast of India. No continuous AIS track available." viewBox="0 0 408 448">
   <defs><pattern id="vc-grid" width="68" height="71" patternUnits="userSpaceOnUse"><path d="M68 0H0V71" fill="none" stroke="#20404a" strokeWidth=".8"/></pattern></defs>
   <rect fill="url(#vc-grid)" width={408} height={448}/>
   {caseData.coast.map((ring,index)=><path key={index} d={line(ring)+'Z'} fill="#233e42" stroke="#48716c"/>)}
   <text x="49" y="128" fill="#8db4ae" letterSpacing="3" fontSize="12">INDIA</text>
   <text x="270" y="296" fill="#749caa" letterSpacing="1.3" fontSize="12">Bay of Bengal</text>
   {layer!=='Green Route'&&<path d={line(baseline.points)} fill="none" stroke="#eeb974" strokeWidth="2.7" strokeDasharray="6 4"/>}
   {layer!=='Baseline'&&<path d={line(optimal.points)} fill="none" stroke="#78efc7" strokeWidth="2.6"/>}
   {[baseline.points[0],baseline.points[baseline.points.length-1]].map((p,i)=>{
    const [x,y]=toXY(p);
    return <g key={i}><circle cx={x} cy={y} r="5" fill="#081820" stroke="#f2fff9" strokeWidth="2"/>
     <text x={x-12} y={y-4} textAnchor="end" fontWeight="600" fontSize="13" fill="#e0f2ec">{i?'Visakhapatnam':'Chennai'}</text></g>})}
  </svg>
  <div className="vc-legend"><span>Estimated baseline</span><span>Green Route</span></div>
  <p>Both lines start and end offshore. The measured departure fixes do not define the rest of the journey.</p>
 </article>
}

export default function VoyageCase(){
 return <section className="fleet vc">
  <article className="fi-card vc-evidence">
   <header><h3>Chennai <ArrowRight size={15}/> Visakhapatnam</h3><span>11–12 December 2026 · India</span></header>
   <p><b>{voyage.name}</b> · Container ship · Voyage {voyage.voyage} · IMO {voyage.imo} · MMSI {voyage.mmsi}</p>
   <div className="fi-port-grid">
    <div><small>Left Chennai · IST</small><strong>{when(voyage.departure)}</strong></div>
    <div><small>Moored at Visakhapatnam · IST</small><strong>{when(voyage.moored)}</strong></div>
    <div><small>Reported voyage length</small><strong>{voyage.reported_nm} nm</strong></div>
    <div><small>Reported average speed</small><strong>{voyage.reported_knots} kn</strong></div>
   </div>
   <p>Public AIS records confirm both port calls. Our local positions cover only the departure. The ship’s actual fuel use and savings are unknown.</p>
   <div className="fi-row vc-links">{Object.entries(voyage.sources).map(([name,url])=><a key={name} href={url} target="_blank" rel="noreferrer">{name} ↗</a>)}</div>
  </article>
  <div className="fi-layout vc-comparison">
   <article className="fi-card">
    <header><h3>12-knot simulation</h3><span className="fi-warn">Separate case study</span></header>
    <p>This study uses forecasts saved before departure. The port-call view uses weather retrieved later. Never add the two estimates together.</p>
    <div className="vc-metric"><strong>{percent.toFixed(2)}%</strong><span>{(fuelSaved*1000).toFixed(0)} kg less fuel</span></div>
    <p>Green Route tested {caseData.candidates} candidates at the recorded departure time using a <a target="_blank" rel="noreferrer" href={caseData.profile_url}>container ship profile ↗</a>. The baseline follows estimated shipping traffic. Both paths use the same archived weather.</p>
    <div className="fi-scroll"><table>
     <thead><tr><th>Model output</th><th>Baseline</th><th>Green Route</th></tr></thead>
     <tbody>{metrics.map(([label,unit,b,g,places])=><tr key={label}><td>{label} ({unit})</td><td>{b.toFixed(places)}</td><td>{g.toFixed(places)}</td></tr>)}</tbody>
    </table></div>
    <p>The model chose a path {(optimal.nm-baseline.nm).toFixed(2)} nm longer. Weaker opposing currents helped the ship arrive {Math.round((baseline.hours-optimal.hours)*60)} minutes earlier at the same speed through water.</p>
   </article>
   <PassageMap/>
  </div>
  <article className="fi-card">
   <header><h3>Evidence and limitations</h3><a href={'data:application/json;charset=utf-8,'+encodeURIComponent(JSON.stringify({...caseData,profile:'Container Ship'},null,2))} download="chennai-vizag-model-comparison.json"><Download size={14}/>Study data</a></header>
   <p>Skypace supplies the local departure and mooring times. Rynda supplies the distance and average speed. EconDB identifies the service and port sequence. Providers can use different port boundaries. The reported {voyage.reported_nm} nm is separate from the model’s {baseline.nm.toFixed(2)} nm baseline.</p>
   <p>The usual 24-hour download window covered {caseData.standard_coverage}% of the model baseline. This study used a 48-hour window and only forecasts downloaded before sailing, from {when(caseData.first_download)} to {when(caseData.last_download)} IST. Coverage indicates available data within 100 km. Forecast accuracy and actual fuel consumption remain unverified.</p>
   <p>Inputs · <a href="https://open-meteo.com/en/docs/marine-weather-api" target="_blank" rel="noreferrer">Open-Meteo Marine</a> · <a href="https://open-meteo.com/en/docs" target="_blank" rel="noreferrer">Open-Meteo wind</a> · <a href="https://datacatalog.worldbank.org/search/dataset/0037580/global-shipping-traffic-density" target="_blank" rel="noreferrer">World Bank traffic density</a> · Natural Earth coastlines</p>
   <details className="fi-method"><summary>Local AIS reports around departure · {voyage.local_reports.length} positions</summary>
    <div className="fi-scroll"><table><thead><tr><th>Time in India</th><th>Latitude</th><th>Longitude</th><th>Speed over ground</th></tr></thead>
     <tbody>{voyage.local_reports.map(f=><tr key={f.utc}><td>{when(f.utc)}</td><td>{f.latitude.toFixed(5)}° N</td><td>{f.longitude.toFixed(5)}° E</td><td>{f.speed_knots} kn</td></tr>)}</tbody></table></div>
   </details>
  </article>
  <MoneySaved view="case" tonnes={fuelSaved} scope="Chennai to Visakhapatnam · Separate 12-knot container ship simulation."/>
 </section>
}
