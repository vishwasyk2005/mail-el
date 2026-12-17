import assert from 'node:assert/strict';
import {test} from 'node:test';
import {evidencePreview,vesselLines} from './vessel-comparison.ts';

const shared = [[74.77,12.91],[80,5],[92.7765,11.676]];
const separate = [[74.77,12.91],[80,5.2],[92.7765,11.676]];
const types = ['Container ship','Oil tanker','Bulk carrier'];
const routes = ['chattanooga','damia','jinling-confidence'].map((id,i)=>({
  fuel_model:{vessel_profile:{id,name:id,ship_type:types[i]}}, optimized:{coordinates:i===1?separate:shared}
}));

test('map labels and agent previews use ship types without changing model identifiers',()=>{
  const lines=vesselLines(routes,routes[0],false);
  assert.deepEqual(lines.map(l=>l.name),['Container Ship','Oil Tanker','Bulk Carrier']);
  const data={vessel_profile:{...routes[1].fuel_model.vessel_profile,reference_tpd:13.15,
    source_label:'Desgagnés',source_url:'https://example.org/damia.pdf',dimensions_url:'damia.pdf'},origin:{name:'Chennai'}};
  assert.deepEqual(JSON.parse(JSON.stringify(data,evidencePreview)),
    {vessel_profile:{ship_type:'Oil tanker',reference_tpd:13.15},origin:data.origin});
  assert.equal(data.vessel_profile.id,'damia');
});

test('all paths retain their real geometry and remain visible when coincident',()=>{
  const lines=vesselLines(routes,routes[0],false);
  assert.deepEqual(lines.map(l=>l.coordinates),[shared,separate,shared]);
  assert.deepEqual(lines.map(l=>l.width),[11,7,3]);
  assert.equal(new Set(lines.map(l=>l.color)).size,3);
  assert.deepEqual(vesselLines(routes,routes[2],false),lines);
  for(const [i,r] of routes.entries()) {
    const solo=vesselLines(routes,r,true);
    assert.equal(solo.length,1);
    assert.equal(solo[0].coordinates,r.optimized.coordinates);
    assert.equal(solo[0].color,lines[i].color);
  }
});
