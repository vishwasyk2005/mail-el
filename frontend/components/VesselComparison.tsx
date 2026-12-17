import {routeComparisonComplete} from '../lib/route-evidence';
import {vesselColors} from '../lib/vessel-comparison';
import {num, type VesselProfile} from '../lib/types';
import type {MapCoordinate} from '../lib/map-types';

type Passage = {
  origin: {name: string};
  destination: {name: string};
  fuel_model: {vessel_profile: VesselProfile};
  optimized: {coordinates: MapCoordinate[]; fuel_t: number; distance_nm: number};
  baseline: {fuel_t: number};
  savings: {fuel_t: number; fuel_pct: number};
};

type Props = {
  routes: Passage[];
  selected: Passage;
  onSelect: (route: Passage) => void;
  solo: boolean;
  setSolo: (value:boolean) => void;
  showBaseline: boolean;
  setShowBaseline: (value:boolean) => void;
};

export default function VesselComparison({routes, selected, onSelect, solo, setSolo, showBaseline, setShowBaseline}:Props) {
  const paths = new Set(routes.map(r=>JSON.stringify(r.optimized.coordinates))).size;
  return <section className="vessel-comparison" aria-label="Compare vessel routes">
    <div className="panel-heading">VESSEL COMPARISON <span>12 KN</span></div>
    <h3>{selected.origin.name} → {selected.destination.name}</h3>
    <div className="vessel-view" role="group" aria-label="Routes on map">
      <button aria-pressed={!solo} onClick={()=>setSolo(false)}>All routes</button>
      <button aria-pressed={solo} onClick={()=>setSolo(true)}>Selected only</button>
    </div>
    <p className="vessel-units">Fuel (t) · Baseline → optimal</p>
    {routes.map(r=>{
      const p=r.fuel_model.vessel_profile;
      const covered=routeComparisonComplete(r);
      return <button className="vessel-result" key={p.id} onClick={()=>onSelect(r)} aria-pressed={r===selected}>
        <i style={{background:vesselColors[p.id]}}/>
        <span><strong>{p.name}</strong><small>{p.ship_type} · {num(r.optimized.distance_nm,1)} nm</small>
          <small>{num(r.baseline.fuel_t,2)} → {num(r.optimized.fuel_t,2)} t</small>
        </span>
        <span className="vessel-saved">{covered?<><strong>{num(r.savings.fuel_t*1000)} kg</strong>
          <small>{num(r.savings.fuel_pct,2)}% saved</small></>:<small>Limited<br/>forecast</small>}</span>
      </button>;
    })}
    <label><input type="checkbox" checked={showBaseline} onChange={e=>setShowBaseline(e.target.checked)}/>
      Show selected ship’s baseline</label>
    <p>Select a ship for details. {paths===1?'All profiles share the same path.':paths<routes.length?'Some profiles share the same path.':'The paths can overlap.'} Coloured bands mark shared sections. Savings are estimates.</p>
  </section>;
}
