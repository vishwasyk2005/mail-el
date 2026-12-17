'use client';

import {useMemo} from 'react';
import {Wind} from 'lucide-react';
import {windSummary,type FleetLane} from '../lib/fleet';

const tonnes=(n:number)=>n.toFixed(2)+' t';
const percent=(n:number)=>n.toFixed(2)+'%';

export default function WindAssist({lanes}:{lanes:FleetLane[]}){
 const {count,total,restored,results}=useMemo(()=>windSummary(lanes),[lanes]);
 if(!total)return null;
 if(!results)return <section className="fi-card wind-study">
  <h3><Wind size={18}/>Rotor sail simulation</h3>
  <p>Verified weather replays for {count} of {total} trips. The equipment comparison requires every assessed trip.</p>
 </section>;
 const setups=[['One rotor',results.single],['Two rotors',results.twin]] as const;
 return <section className="fi-card wind-study" aria-label="Optional rotor sail simulation">
  <div className="wind-overview">
   <div>
    <h3><Wind size={18}/>Routing with rotor sails</h3>
    <p>Hypothetical equipment on the same {total} trips at 12 kn. Combined savings use the original baseline without sails.</p>
   </div>
   {setups.map(([name,x])=><div className="wind-result" key={name}>
    <b>{name}</b>
    <span>Lower lift <strong>{percent(x.lowerLift)}</strong></span>
    <span>Study lift <strong>{percent(x.percent)}</strong></span>
   </div>)}
  </div>
  <details>
   <summary>Separate the fuel saved by routing and equipment</summary>
   <p>Without sails, the baseline uses {tonnes(results.base)} and Green Route uses {tonnes(results.green)}. The table uses the study lift coefficient. The last column compares both paths with identical equipment.</p>
   <div className="wind-rows">{setups.map(([name,x])=><div key={name}>
    <b>{name}</b>
    <span>Baseline with sails<strong>{tonnes(x.fitted)}</strong></span>
    <span>Green Route with sails<strong>{tonnes(x.fuel)}</strong></span>
    <span>Extra saving from sails<strong>{tonnes(x.additional)}</strong></span>
    <span>Combined saving<strong>{tonnes(x.saved)}</strong></span>
    <span>Routing with equal equipment<strong>{percent(x.routing)}</strong></span>
   </div>)}</div>
   <p>Spinning cylinders use crosswinds to help propel a ship. Both paths keep their original departure, course and speed. At each step we compare motor fuel against engine fuel saved, including drag when stopped. We limit the engine credit to loads above 20% of rated power.</p>
   <p>Each rotor measures 35 m × 5 m. Study lift uses a coefficient of 12.5 and lower lift uses 8.75. These are two model assumptions. Actual ships may lack deck space, and rotors may interfere. This study assumes independent rotors and uses modelled winds at 10 m. No installation or onboard fuel measurements have been verified.</p>
   {restored>0&&<p>For {restored} of {total} trips we downloaded historical weather again. Both fuel totals without sails had to match the stored trip within 0.1 kg each.</p>}
   <p><a href="https://research.manchester.ac.uk/files/29637590/POST-PEER-REVIEW-PUBLISHERS.PDF#page=3" target="_blank" rel="noreferrer">Rotor model and sensitivity study</a> · <a href="https://greenvoyage2050.imo.org/wp-content/uploads/2021/07/Fourth-IMO-GHG-Study-2020-Full-report-and-annexes_compressed.pdf#page=99" target="_blank" rel="noreferrer">IMO auxiliary fuel rates</a> · <a href="https://www.epa.gov/sites/default/files/2020-10/documents/420b20046.pdf#page=46" target="_blank" rel="noreferrer">EPA low-load guidance</a></p>
  </details>
 </section>;
}
