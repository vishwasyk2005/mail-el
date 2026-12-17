import assert from 'node:assert/strict';
import {test} from 'node:test';
import {isIndianPort} from './types.ts';

test('Indian port directory counts each matching entry once and excludes other countries',()=>{
 const ports=[
  {country:'India',country_code:'IND'}, {country_code:'IN'}, {country_code:'ind'},
  {country:' India '}, {country:'Indonesia',country_code:'IDN'}, {country:'Sri Lanka'}, {}
 ];
 assert.deepEqual(ports.filter(isIndianPort),ports.slice(0,4));
});
