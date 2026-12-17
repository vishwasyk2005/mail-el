import {useContext} from 'react';
import {PriceContext} from './MoneySaved';
import {inr,priceSavings,routeFuelMix} from '../lib/fuel-prices';
import {routeComparisonComplete} from '../lib/route-evidence';
import {vesselColors, vesselLabel, type ComparisonView} from '../lib/vessel-comparison';
import {num, type VesselProfile} from '../lib/types';
import type {MapCoordinate} from '../lib/map-types';

type Passage = {
  origin: {name: string};
  destination: {name: string};
  fuel_model: {vessel_profile: VesselProfile};
  optimized: {coordinates: MapCoordinate[]; fuel_t: number; distance_nm: number; fixed_fuel_t?:number};
  baseline: {fuel_t: number; fixed_fuel_t?:number};
  savings: {fuel_t: number; fuel_pct: number};
};

type Props = {
  routes: Passage[];
  selected: Passage;
  onSelect: (route: Passage) => void;
  mode: ComparisonView;
  setMode: (value:ComparisonView) => void;
  showBaseline: boolean;
  setShowBaseline: (value:boolean) => void;
};

export default function VesselComparison({routes, selected, onSelect, mode, setMode, showBaseline, setShowBaseline}:Props) {
  const prices=useContext(PriceContext);
  const paths = new Set(routes.map(r=>JSON.stringify(r.optimized.coordinates))).size;
  return <section className="vessel-comparison" aria-label="Compare vessel routes">
    <div className="panel-heading">VESSEL COMPARISON <span>12 KN</span></div>
    <h3>{selected.origin.name} → {selected.destination.name}</h3>
    <div className="vessel-view" role="group" aria-label="Routes on map">
      <button aria-pressed={mode==='spaced'} onClick={()=>setMode('spaced')} title="Space close lines apart on the map">Spaced</button>
      <button aria-pressed={mode==='exact'} onClick={()=>setMode('exact')} title="Show all routes at their calculated positions">Exact</button>
      <button aria-pressed={mode==='single'} onClick={()=>setMode('single')} title="Show the selected vessel’s exact route">Selected only</button>
    </div>
    <p className="vessel-units">Fuel (t) · Baseline → optimal <span>Est. savings</span></p>
    {routes.map(r=>{
      const p=r.fuel_model.vessel_profile;
      const covered=routeComparisonComplete(r);
      const cost=priceSavings(prices,routeFuelMix(r,covered));
      return <button className="vessel-result" key={p.id} onClick={()=>onSelect(r)} aria-pressed={r===selected}>
        <i style={{background:vesselColors[p.id]}}/>
        <span><strong>{vesselLabel(p)}</strong><small>{num(r.optimized.distance_nm,1)} nm</small>
          <small>{num(r.baseline.fuel_t,2)} → {num(r.optimized.fuel_t,2)} t</small>
        </span>
        <span className="vessel-saved">{covered?<><strong>{num(r.savings.fuel_t*1000)} kg</strong>
          <small>{num(r.savings.fuel_pct,2)}% saved</small>
          <small className="vessel-money">{cost?inr(cost.total):'—'}</small></>:<small>Limited<br/>forecast</small>}</span>
      </button>;
    })}
    <label><input type="checkbox" checked={showBaseline} onChange={e=>setShowBaseline(e.target.checked)}/>
      Show selected ship’s baseline</label>
    <p>{paths===1?'All three ships follow the same path. ':paths<routes.length?'Two ships follow the same path. ':''}
      {mode==='spaced'?'Nearby lines are spaced for clarity. Choose Exact to see their true positions.':
        mode==='exact'?'Routes show their true positions. Use Spaced to see overlapping sections.':
        'Select a ship above to see its exact route.'}</p>
  </section>;
}
