import assert from 'node:assert/strict';
import {test} from 'node:test';
import {vesselLines} from './vessel-comparison.ts';

const shared = [[74.77,12.91],[80,5],[92.7765,11.676]];
const separate = [[74.77,12.91],[80,5.2],[92.7765,11.676]];
const routes = ['chattanooga','damia','jinling-confidence'].map((id,i)=>({
  fuel_model:{vessel_profile:{id,name:id}}, optimized:{coordinates:i===1?separate:shared}
}));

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
