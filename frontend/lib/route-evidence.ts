/** Exact comparison proof for new missions and older saved voyage segments. */
export function routeComparisonComplete(route:any):boolean {
 if(!route||typeof route!=='object')return false;
 if(route.evidence&&Object.prototype.hasOwnProperty.call(route.evidence,'complete_comparison'))return route.evidence.complete_comparison===true;
 return ['baseline','optimized'].every(name=>{
  const segments=route[name]?.voyage_conditions;
  if(!Array.isArray(segments)||segments.length===0)return false;
  let positive=false;
  for(const segment of segments){
   if(!segment||typeof segment.distance_nm==='boolean'||segment.distance_nm==null)return false;
   const distance=Number(segment.distance_nm);
   if(!Number.isFinite(distance)||distance<0)return false;
   if(distance===0)continue;
   positive=true;
   if(segment.forecast_status!=='AVAILABLE'||segment.wind_forecast_status!=='AVAILABLE')return false;
  }
  return positive;
 });
}
