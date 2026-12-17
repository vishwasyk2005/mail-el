'use client';
import {createContext,useContext,useEffect,useRef,useState} from 'react';
import {createPortal} from 'react-dom';
import {ArrowUpRight,IndianRupee,X} from 'lucide-react';
import {formatDay} from '../lib/fleet';
import {inr,priceSavings,type FuelMix,type FuelPrices} from '../lib/fuel-prices';
import OceanArt from './OceanArt';

export const PriceContext=createContext<FuelPrices|undefined>(undefined);
type Props=FuelMix & {view:'overview'|'planner'|'daily'|'case'|'route';scope:string;vessel?:string};
const mass=(n:number)=>n.toLocaleString('en-IN',{maximumFractionDigits:6})+' t';

export default function MoneySaved({view,scope,vessel,...mix}:Props){
 const prices=useContext(PriceContext);
 const result=priceSavings(prices,mix);
 const [show,setShow]=useState(false);
 const dialog=useRef<HTMLDialogElement>(null);
 useEffect(()=>{if(show)dialog.current?.showModal()},[show]);
 const label=result&&result.total<0?'Est. extra fuel cost':'Est. money saved';
 const date=prices?formatDay(prices.fuel_date):'';
 const note=result?(vessel?vessel+' · ':'')+'Mumbai · '+date:
  mix.tonnes==null?(view==='route'?'Complete route comparison required':'No eligible comparisons'):'Price or fuel mix unavailable';
 const overview=view==='overview';
 return <>
  <button type="button" className={'money-card money-'+view+(overview?' ocean-stat':'')} data-scene="rupee"
   disabled={!result} aria-haspopup="dialog" onClick={()=>setShow(true)}>
   <span>{!overview&&<IndianRupee size={16}/>}{label}{result&&<ArrowUpRight size={13}/>}</span>
   <strong>{result?inr(Math.abs(result.total)):'—'}</strong>
   <small>{note}</small>
   {overview&&<OceanArt scene="rupee"/>}
  </button>
  {show&&result&&prices&&createPortal(
   <dialog ref={dialog} className="money-dialog" aria-label="Fuel cost calculation"
    onClose={()=>setShow(false)} onClick={e=>{if(e.target===e.currentTarget)dialog.current?.close()}}>
    <div>
     <header><h2>Estimated fuel cost {result.total<0?'increase':'savings'}</h2>
      <button aria-label="Close calculation" onClick={()=>dialog.current?.close()}><X size={19}/></button>
     </header>
     <p>{scope}</p>
     <div className="money-total"><strong>{inr(Math.abs(result.total),2)}</strong><span>{mass(result.tonnes)} net fuel saved</span></div>
     <h3>Mumbai delivered fuel prices · {date}</h3>
     {result.parts.map(row=><div className="money-grade" key={row.grade}>
      <div><b>{row.grade}</b><b>{inr(row.value,2)}</b></div>
      <div><span>{mass(row.mass)} × {inr(row.rate,2)}/t</span><span>US${row.usd.toFixed(2)}/t</span></div>
      <small>Price used for {row.usage}</small>
     </div>)}
     {!result.parts.length&&<p>The two routes use the same amount of fuel.</p>}
     <p>We multiply the tonnes saved for each fuel by the Mumbai benchmark, then convert the total at {inr(prices.inr_per_usd,4)} per US dollar ({formatDay(prices.fx_date)}). Rounding comes last.</p>
     <p>These model estimates use the dates shown. VLSFO stands in for heavy or unspecified fuel, and marine gas oil (MGO) stands in for marine diesel. Actual bills depend on the grade, port and contract.</p>
     <footer><a href={prices.market_url} target="_blank" rel="noreferrer">CommodityScope · Mumbai ↗</a>
      <a href={prices.fx_url} target="_blank" rel="noreferrer">RBI · FBIL exchange rate ↗</a></footer>
    </div>
   </dialog>,document.body)}
 </>
}
