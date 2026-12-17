import assert from 'node:assert/strict';
import {test} from 'node:test';
import {priceSavings,inr,routeFuelMix} from './fuel-prices.ts';

const prices={vlsfo:824.92,mgo05:1394.30,mgo01:1402.10,inr_per_usd:92.1442};
function passage(main,aux,tonnes=1){
 return {fuel_model:{vessel_profile:main?{variable_fuel:main,fixed_fuel:aux}:null},
  baseline:{fixed_fuel_t:.4},optimized:{fixed_fuel_t:.42},savings:{fuel_t:tonnes}};
}
test('individual route pricing follows the calculated vessel and the custom fuel default',()=>{
 const cost=(r)=>priceSavings(prices,routeFuelMix(r,true)).total;
 assert.equal(inr(cost(passage('HFO','HFO')),2),'₹76,011.59');
 assert.equal(inr(cost(passage('MDO','MDO')),2),'₹1,28,476.66');
 assert.equal(inr(cost(passage(null,null)),2),'₹76,011.59');
 assert.ok(Math.abs(cost(passage('HFO','MGO'))-(1.02*824.92-.02*1402.1)*92.1442)<1e-7);
 assert.ok(cost(passage('HFO','MGO',0))<0);
 assert.equal(cost(passage('MDO','MDO',0)),0);
});
test('a partial forecast, missing mixed-fuel split or unsupported fuel cannot produce rupee savings',()=>{
 const bulk=passage('HFO','MGO');
 assert.equal(priceSavings(prices,routeFuelMix(bulk,false)),null);
 delete bulk.baseline.fixed_fuel_t;
 assert.equal(priceSavings(prices,routeFuelMix(bulk,true)),null);
 assert.equal(priceSavings(prices,routeFuelMix(passage('LNG','MGO'),true)),null);
 assert.equal(priceSavings(prices,routeFuelMix({},true)),null);
});
test('Mumbai prices use the precise saved mass, separated by grade, then round in rupees',()=>{
 const value=priceSavings(prices,{tonnes:24.352,mdo:3.901});
 assert.equal(value.parts.length,2);
 assert.equal(inr(value.total,2),'₹20,55,700.54');
 assert.equal(inr(priceSavings(prices,{tonnes:24.679601128882933}).total),'₹18,75,936');
});
test('an auxiliary fuel increase offsets savings on the main engine',()=>{
 const result=priceSavings(prices,{tonnes:1,mgo:-.02});
 assert.ok(Math.abs(result.total-(1.02*824.92-.02*1402.1)*92.1442)<1e-7);
 assert.ok(priceSavings(prices,{tonnes:-.1}).total<0);
});
test('unknown amounts and invalid pricing are distinct from a measured model zero',()=>{
 assert.equal(priceSavings(prices,{tonnes:0}).total,0);
 for(const mix of [{tonnes:null},{tonnes:1,mgo:null},{tonnes:NaN},{tonnes:Infinity}])
  assert.equal(priceSavings(prices,mix),null);
 for(const input of [undefined,{...prices,inr_per_usd:-2},{...prices,vlsfo:0}])
  assert.equal(priceSavings(input,{tonnes:1}),null);
});
