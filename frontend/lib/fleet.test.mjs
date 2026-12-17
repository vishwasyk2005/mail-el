import assert from 'node:assert/strict';
import {test} from 'node:test';
import {shiftDay,istDate,formatTonnes,dailyCsv,portPairCsv,fleetPlan,planCsv,fleetSeries,windSummary,pathSearchSummary} from './fleet.ts';

test('Indian arrival dates cross the UTC boundary and the year',()=>{
 assert.equal(istDate('2026-12-31T18:29:00Z'),'2026-12-31');
 assert.equal(istDate('2026-12-31T18:30:00Z'),'2027-01-01');
 assert.equal(shiftDay('2027-01-01',-1),'2026-12-31');
});

test('missing evidence stays blank and a modelled zero is visible',()=>{
 assert.equal(formatTonnes(null),'—');
 assert.equal(formatTonnes(0),'0 t');
 assert.equal(formatTonnes(.035),'35 kg');
 const row={date:'2026-12-01',reports:10,ships:2,completed:0,included:0,pending:0,baseline_t:null,optimal_t:null,saved_t:null,co2_t:null,percent:null};
 const csv=dailyCsv([row,{...row,included:1,completed:1,baseline_t:1,optimal_t:1,saved_t:0,co2_t:0,percent:0}]);
 assert.ok(csv.includes('2026-12-01,10,2,0,0,0,,,,,\r\n'));
 assert.ok(csv.endsWith(',1,1,0,0,0'));
 const pairs=portPairCsv([row,{...row,completed:1,included:1,baseline_t:1,optimal_t:1,saved_t:0,co2_t:0,percent:0}]);
 assert.match(pairs,/2026-12-01,0,0,,,,,,port-call sample/);
 assert.match(pairs,/2026-12-01,1,1,1,1,0,0,0,port-call sample/);
 assert.doesNotMatch(pairs,/regional_reports/);
});

function trip(id,from,to,date,baseline,saved,departure=date){
 return {id,imo:id,origin:from,destination:to,origin_id:from,destination_id:to,
  arrival:date+'T19:00:00+05:30',departure:departure+'T03:00:00+05:30',
  status:'included',baseline_t:baseline,optimal_t:baseline-saved,saved_t:saved,co2_t:saved*3.114};
}
const a=trip('1','A','B','2026-12-01',50,3);
const b=trip('2','A','B','2026-12-03',50,1);
const c=trip('3','B','A','2026-12-04',400,6);
const empty={...a,id:'4',status:'partial'};

test('expanded path checks count each trip once and keep untouched fuel in the denominator',()=>{
 const x={...a,path_search:{paths:8,shared:2,extra_t:1,matched:true}};
 const y={...b,path_search:{paths:3,shared:0,extra_t:0,matched:false}};
 const p=fleetPlan([x,y,c,empty,x],'2026-12-07',7,1,'repeat');
 const info=pathSearchSummary(p.lanes);
 assert.equal(info.checked,2);
 assert.equal(info.paths,11);
 assert.equal(info.restored,1);
 assert.equal(info.improved,1);
 assert.equal(info.previousPct,1.8);
 assert.equal(p.fleet.percent,2);
 assert.equal(pathSearchSummary([]),null);
});

test('equipment and route savings use matched totals and preserve adverse winds',()=>{
 const burns=(n,change)=>({unassisted:n,single:n-change,twin:n-2*change,single_low:n-.5*change,twin_low:n-change});
 const fit=(v,change)=>({...v,wind_assist:{version:'rotor-1',baseline:burns(v.baseline_t,change),
  optimal:burns(v.optimal_t,change),restored:v===a}});
 const plan=fleetPlan([fit(a,-1),fit(c,10),empty,fit(a,-1)],'2026-12-07',7,1,'total');
 const {results:x,count,restored}=windSummary(plan.lanes);
 assert.equal(count,2);
 assert.equal(restored,1);
 assert.equal(plan.fleet.percent,2);
 assert.equal(x.single.additional,9);
 assert.equal(x.single.percent,4);
 assert.equal(x.twin.percent,6);
 assert.equal(x.twin.lowerLift,4);
 assert.equal(x.twin.routing,900/432);
 for(const changed of [b,{...fit(b,1),optimal_t:40},fit(b,NaN)]){
  const partial=windSummary(fleetPlan([fit(a,1),changed],'2026-12-07',7,2,'total').lanes);
  assert.equal(partial.results,null);
  assert.equal(partial.count,1);
 }
});

test('fleet uses weighted tonnes, excludes incomplete rows and preserves direction',()=>{
 const p=fleetPlan([a,b,c,empty,a],'2026-12-07',7,1,'total');
 assert.equal(p.available,4);
 assert.equal(p.fleet.count,3);
 assert.equal(p.lanes.length,2);
 assert.equal(p.fleet.percent,2);
 assert.equal(p.pilot.saved,6);
 assert.equal(p.pilot.percent,1.5);
 assert.equal(p.fleetReduction,1.2);
 assert.equal(p.share,60);
 assert.equal(p.stress.count,0);
 assert.equal(p.chosen[0].origin,'B');
 assert.match(planCsv(p),/"yes","B","A",/);
 assert.match(planCsv(p),/Port-call sample/);
});

test('remove exactly one top trip per direction and reject one-offs in repeat mode',()=>{
 const p=fleetPlan([a,b,c],'2026-12-07',7,3,'repeat');
 assert.equal(p.chosen.length,1);
 assert.equal(p.chosen[0].origin,'A');
 assert.equal(p.pilot.saved,4);
 assert.equal(p.stress.saved,1);
 assert.equal(p.fleetReduction,.8);
 const tied=fleetPlan([a,{...a,id:'other'}],'2026-12-07',7,1,'repeat');
 assert.equal(tied.stress.saved,3);
 assert.equal(tied.chosen[0].rest.count,1);
});

test('earlier selection cannot see later performance or a trip spanning the date split',()=>{
 const later=trip('5','A','B','2026-12-07',60,50);
 const inProgress=trip('6','A','B','2026-12-05',400,300,'2026-12-04');
 const returned=trip('7','B','A','2026-12-06',40,.25,'2026-12-05');
 const p=fleetPlan([a,b,c,later,inProgress,returned],'2026-12-07',7,1,'total');
 assert.equal(p.check.split,'2026-12-05');
 assert.equal(p.chosen[0].origin,'A');
 assert.equal(p.check.earlierPicks[0].origin,'B');
 assert.equal(p.check.earlier,3);
 assert.equal(p.check.spanning,1);
 assert.equal(p.check.later.count,2);
 assert.equal(p.check.matched.saved,.25);
 assert.equal(p.check.repeated,1);
});

test('empty reports, IST cutoff, zero savings and genuine missing results stay distinct',()=>{
 const p=fleetPlan([a,empty],'2026-12-08',7,1,'repeat');
 assert.equal(p.available,0);
 assert.equal(p.fleet.percent,null);
 assert.equal(p.share,null);
 assert.equal(p.check.matched.percent,null);
 const zero=trip('5','A','B','2026-12-03',100,0);
 zero.arrival='2026-12-02T18:30:00Z';
 const plan=fleetPlan([zero],'2026-12-09',7,1,'total');
 assert.equal(plan.fleet.percent,0);
 assert.equal(plan.fleet.saved,0);
 assert.equal(plan.chosen.length,0);
 assert.equal(plan.share,null);
});

test('charts distinguish missing days from zero and compute the running percentage from tonnes',()=>{
 const day=(included,baseline_t,saved_t)=>({included,baseline_t,saved_t,co2_t:saved_t===null?null:saved_t*3.114});
 const series=fleetSeries([day(0,null,null),day(1,10,1),day(0,null,null),day(1,90,0)]);
 assert.deepEqual(series.map(d=>d.running),[null,1,1,1]);
 assert.deepEqual(series.map(d=>d.weighted),[null,10,10,1]);
 assert.deepEqual(series.map(d=>d.daily),[null,1,null,0]);
 assert.deepEqual(series.map(d=>d.known),[false,true,false,true]);
 assert.equal(series.at(-1).co2,0);
 assert.deepEqual(fleetSeries([]),[]);
});
