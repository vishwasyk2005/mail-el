import assert from 'node:assert/strict';
import {test} from 'node:test';
import {spaceVesselPaths} from './route-spacing.ts';

const horizontal = (y=0) => [{x:0,y},{x:100,y}];
const atMiddle = paths => paths.map(line=>line.find(p=>p.x===50).y);

test('three coincident routes fan out, without moving endpoints or mutating coordinates',()=>{
  const tracks=[horizontal(),horizontal(),horizontal()];
  const original=structuredClone(tracks);
  const spaced=spaceVesselPaths(tracks);
  assert.deepEqual(atMiddle(spaced),[-8,0,8]);
  assert.deepEqual(tracks,original);
  for(const line of spaced) assert.deepEqual([line[0],line.at(-1)],horizontal());
});

test('different waypoint spacing, repeated points and small differences still give three clear lines',()=>{
  const tracks=[horizontal(),[{x:0,y:0},{x:25,y:0},{x:25,y:0},{x:100,y:0}],horizontal(1)];
  const [a,b,c]=atMiddle(spaceVesselPaths(tracks));
  assert.ok(Math.abs(b-a-8)<1e-6 && Math.abs(c-b-8)<1e-6);
});

test('only the shared pair moves and a single selected path stays exact',()=>{
  const far=horizontal(30);
  assert.deepEqual(atMiddle(spaceVesselPaths([horizontal(),far,horizontal()])),[-4,30,4]);
  assert.deepEqual(spaceVesselPaths([far]),[far]);
  assert.deepEqual(atMiddle(spaceVesselPaths([horizontal(),horizontal(12),far])),[0,12,30]);
});

test('baseline stays fixed with clearance for three coincident ships',()=>{
  const baseline=horizontal();
  const y=atMiddle(spaceVesselPaths([horizontal(),horizontal(),horizontal()],baseline));
  assert.deepEqual([...y,0].sort((a,b)=>a-b),[-14,-7,0,7]);
  assert.deepEqual(baseline,horizontal());
});

test('spacing follows the direction of travel and tapers back to the port',()=>{
  const north=[{x:12,y:100},{x:12,y:0}];
  const lines=spaceVesselPaths([north,north,north]);
  assert.deepEqual(lines.map(line=>line.find(p=>p.y===50).x),[4,12,20]);
  assert.ok(lines[2][1].x>12 && lines[2][1].x<20);
  assert.deepEqual(spaceVesselPaths([[],[north[0]],north]).slice(0,2),[[],[north[0]]]);
});
