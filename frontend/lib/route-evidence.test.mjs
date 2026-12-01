import test from 'node:test';
import assert from 'node:assert/strict';
import {routeComparisonComplete} from './route-evidence.ts';

const covered=()=>({distance_nm:10,forecast_status:'AVAILABLE',wind_forecast_status:'AVAILABLE'});
const legacy=()=>({baseline:{voyage_conditions:[covered()]},optimized:{voyage_conditions:[covered()]}});

test('new comparison flags cannot be overridden by an old supported label',()=>{
 const route=legacy();
 for(const flag of [false,null,'true',1])assert.equal(routeComparisonComplete({...route,evidence:{status:'SUPPORTED',complete_comparison:flag}}),false);
 assert.equal(routeComparisonComplete({evidence:{complete_comparison:true}}),true);
});
test('an old positive saving with even a tiny missing segment is not established',()=>{
 const route=legacy();
 route.savings={fuel_pct:8.28,fuel_t:8.766};
 assert.equal(routeComparisonComplete(route),true);
 route.optimized.voyage_conditions.push({distance_nm:.00000001,forecast_status:'UNAVAILABLE',wind_forecast_status:'UNAVAILABLE'});
 assert.equal(routeComparisonComplete(route),false);
});
test('legacy proof requires both positive-distance passages and valid segment inputs',()=>{
 for(const invalid of [[],[{...covered(),distance_nm:-1}],[{...covered(),distance_nm:true}],[{...covered(),distance_nm:Infinity}]]){
  const route=legacy();route.baseline.voyage_conditions=invalid;
  assert.equal(routeComparisonComplete(route),false);
 }
 const route=legacy();route.optimized.voyage_conditions.push({distance_nm:0,forecast_status:'UNAVAILABLE'});
 assert.equal(routeComparisonComplete(route),true);
});
