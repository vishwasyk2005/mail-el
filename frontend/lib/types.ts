import type {FuelPrices} from './fuel-prices';
export type Mission = 'control' | 'route' | 'agents' | 'data' | 'impact' | 'fleet' | 'status';
export interface Port {id:string;name:string;latitude:number;longitude:number;country?:string;country_code?:string}
export function isIndianPort(port:Pick<Port,'country'|'country_code'>):boolean {
 const code=port.country_code?.trim().toUpperCase();
 return code==='IND'||code==='IN'||port.country?.trim().toLowerCase()==='india';
}
export interface Vessel {id:string;name:string;mmsi?:string;latitude:number;longitude:number;speed?:number;course?:number;timestamp?:string;source?:string;provenance?:string;events?:any[];track?:any[];geographic_context?:string;original_timestamp?:string}
export interface Provider {id:string;name:string;status:string;records:number|null;provenance:string;detail?:string;last_refresh?:string;dataset?:string}
export interface Trace {agent:string;agent_name?:string;timestamp:string;status:string;message:string;output?:any}
export interface VesselProfile {
 id:string;name:string;ship_type:string;dwt:number;draft_m:number;speed_knots:number;
 variable_fuel:string;fixed_fuel:string;
 reference_tpd:number;rate_note:string;scope_note:string;source_label:string;source_url:string;
 frontal_area_m2:number;area_source:string;carbon_source:string;
 overall_m:number;beam_m:number;engine_mcr_kw:number;geometry_note:string;dimensions_url:string;
 additional_source?:string;hydrodynamics?:{model:string;method_url:string;lpp_m:number;block_coefficient:number};
}
export interface Bootstrap {fuel_prices?:FuelPrices;vessel_profiles?:VesselProfile[];providers:Provider[];stats:Record<string,number>;ports:Port[];vessels:Vessel[];marine:any[];agents:any[];scenarios:{routes:{origin_id:string;destination_id:string;name:string}[]};recent_missions?:{id:string;type:string}[]}
export function sourceTime(value?:string):number {
 if(!value)return NaN;
 const normalized=value.trim().replace(/ UTC$/,'').replace(/^(\d{4}-\d{2}-\d{2}) /,'$1T').replace(/\.(\d{3})\d+/,'\.$1').replace(/\s*([+-]\d{2}):?(\d{2})$/,'$1:$2');
 return Date.parse(/[Zz]$|[+-]\d{2}:\d{2}$/.test(normalized)?normalized:normalized+'Z');
}
export function sourceTimeLabel(value?:string):string {const time=sourceTime(value);return Number.isFinite(time)?new Date(time).toLocaleString('en-GB',{timeZone:'UTC'})+' UTC':'Time unavailable'}
export function mergeTraces(existing:Trace[],incoming:Trace[]):Trace[]{const found=new Map<string,Trace>();for(const t of [...existing,...incoming])found.set(`${t.timestamp}|${t.agent}|${t.message}`,t);return [...found.values()].sort((a,b)=>a.timestamp.localeCompare(b.timestamp)).slice(-80)}
export const emptyBootstrap:Bootstrap={providers:[],stats:{},ports:[],vessels:[],marine:[],agents:[],scenarios:{routes:[]}};
class ApiRequestError extends Error {}

function responseError(status:number,detail:unknown):string {
 if(typeof detail==='string'&&detail.trim())return detail;
 if(status===422&&Array.isArray(detail)){
  const labels:Record<string,string>={origin_id:'Departure port',destination_id:'Arrival port',speed_knots:'Cruise speed',reference_fuel_tpd:'Fuel burn',planned_at:'Departure time',safety_buffer_km:'Coastline buffer'};
  const messages=detail.map(item=>{
   if(!item||typeof item.msg!=='string')return '';
   const location=Array.isArray(item.loc)?item.loc.filter((part:unknown)=>!['body','query','path'].includes(String(part))).join('.') : '';
   return `${labels[location]||location||'Voyage settings'}: ${item.msg}`;
  }).filter(Boolean);
  if(messages.length)return messages.join(' ');
 }
 if(status===422)return 'Please check the voyage settings and try again.';
 if(status===429)return 'Another passage is being calculated. Wait for it to finish, then try again.';
 if(status===504)return 'The route calculation timed out. Please try again or choose a shorter passage.';
 if(status===502)return 'The backend connection was interrupted before the result arrived. Please try again.';
 if(status===503)return 'The route service is busy or restarting. Please wait a moment and try again.';
 if(status>=500)return 'The calculation failed on the server. Please try again.';
 if(status===404)return 'The requested record could not be found.';
 return `The request could not be completed (HTTP ${status}).`;
}

export async function api<T=any>(path:string,body?:unknown):Promise<T>{
 const comparison=path.split('?')[0]==='routes/compare-vessels';
 const routeRequest=comparison||path.split('?')[0]==='routes/optimize';
 const controller=new AbortController();
 const timer=setTimeout(()=>controller.abort(),comparison?630_000:routeRequest?210_000:30_000);
 try{
  const r=await fetch(`/api/${path}`,{method:body===undefined?'GET':'POST',headers:body===undefined?{}:{'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body),signal:controller.signal});
  if(!r.ok){
   let detail:unknown;
   try{detail=(await r.json()).detail;}catch{}
   throw new ApiRequestError(responseError(r.status,detail));
  }
  try{return await r.json();}catch{
   if(controller.signal.aborted)throw new ApiRequestError('The request timed out. Please try again.');
   throw new ApiRequestError('The service returned an unreadable response. Please try again.');
  }
 }catch(error){
  if(error instanceof ApiRequestError)throw error;
  if(controller.signal.aborted)throw new ApiRequestError(routeRequest?'The route calculation took too long. Please try again or choose a shorter passage.':'The request timed out. Please try again.');
  throw new ApiRequestError('Cannot reach the backend. Check that the project is still running and try again.');
 }finally{clearTimeout(timer);}
}
export const num=(v:unknown,d=0)=>typeof v==='number'&&Number.isFinite(v)?v.toLocaleString('en-IN',{maximumFractionDigits:d}):'—';
