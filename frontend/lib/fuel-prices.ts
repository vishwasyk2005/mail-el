export type FuelPrices = {
 fuel_date:string; fx_date:string; market_url:string; fx_url:string;
 inr_per_usd:number; vlsfo:number; mgo05:number; mgo01:number;
};
export type FuelMix = {tonnes?:number|null; mdo?:number|null; mgo?:number|null};
type RouteFuel = {
 savings?:{fuel_t?:number};
 fuel_model?:{vessel_profile?:{variable_fuel:string;fixed_fuel:string}|null};
 baseline?:{fixed_fuel_t?:number};
 optimized?:{fixed_fuel_t?:number};
};

// Price the calculated profile, even if the user has since edited the planner.
// Use the same fuel total and signed auxiliary difference as Overview.
export function routeFuelMix(route:RouteFuel,complete:boolean):FuelMix{
 const tonnes=route.savings?.fuel_t;
 if(!complete||tonnes==null||!Number.isFinite(tonnes))return {tonnes:null};
 const profile=route.fuel_model?.vessel_profile;
 if(!profile)return {tonnes}; // Custom burn rate uses the residual fuel benchmark.
 const main=profile.variable_fuel,aux=profile.fixed_fuel;
 if(![main,aux].every(g=>['HFO','MDO','MGO'].includes(g)))return {tonnes,mdo:null,mgo:null};
 const before=route.baseline?.fixed_fuel_t,after=route.optimized?.fixed_fuel_t;
 let fixed=0;
 if(main!==aux){
  if(before==null||after==null||!Number.isFinite(before)||!Number.isFinite(after)||before<0||after<0)
   return {tonnes,mdo:null,mgo:null};
  fixed=before-after;
 }
 const saved=(grade:string)=>(main===grade?tonnes-fixed:0)+(aux===grade?fixed:0);
 return {tonnes,mdo:saved('MDO'),mgo:saved('MGO')};
}

// A negative saving for an individual fuel is an extra cost, even if the
// total tonnes fell. Keep full precision until displaying the total.
export function priceSavings(prices:FuelPrices|undefined,{tonnes,mdo=0,mgo=0}:FuelMix){
 if(!prices || tonnes==null || mdo==null || mgo==null ||
    ![tonnes,mdo,mgo].every(Number.isFinite) ||
    ![prices.inr_per_usd,prices.vlsfo,prices.mgo05,prices.mgo01].every(n=>Number.isFinite(n)&&n>0))return null;
 const parts=[
  {grade:'VLSFO 0.5%',mass:tonnes-(mdo+mgo),usd:prices.vlsfo,usage:'Heavy fuel oil and custom fuel rates'},
  {grade:'MGO 0.5%',mass:mdo,usd:prices.mgo05,usage:'Marine diesel oil (MDO)'},
  {grade:'MGO 0.1%',mass:mgo,usd:prices.mgo01,usage:'Low-sulphur marine gas oil'}
 ].filter(p=>Math.abs(p.mass)>1e-12).map(p=>{
  const rate=p.usd*prices.inr_per_usd;
  return {...p,rate,value:p.mass*rate};
 });
 const total=parts.reduce((value,p)=>value+p.value,0);
 return Number.isFinite(total)?{parts,total,tonnes}:null;
}

export function inr(n:number,digits=0){
 return new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR',
  minimumFractionDigits:digits,maximumFractionDigits:digits}).format(n);
}
