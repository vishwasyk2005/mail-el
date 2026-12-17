import assert from 'node:assert/strict';
import {test} from 'node:test';
import {runInNewContext} from 'node:vm';
import {isLightMode,saveTheme,themeInit,themeKey} from './theme.ts';

test('first paint uses dark by default and restores only a valid light preference',()=>{
 for(const saved of [undefined,'dark','light','unrecognised']){
  const document={documentElement:{dataset:{}}};
  runInNewContext(themeInit,{document,localStorage:{getItem(key){
   assert.equal(key,themeKey);
   return saved;
  }}});
  assert.equal(document.documentElement.dataset.theme==='light',saved==='light');
 }
});

test('the toggle persists both choices and keeps working if storage is blocked',()=>{
 const priorStorage=Object.getOwnPropertyDescriptor(globalThis,'localStorage');
 const priorDocument=Object.getOwnPropertyDescriptor(globalThis,'document');
 const document={documentElement:{dataset:{}}};
 const saved=new Map();
 try{
  Object.defineProperty(globalThis,'document',{configurable:true,value:document});
  Object.defineProperty(globalThis,'localStorage',{configurable:true,value:{setItem:(k,v)=>saved.set(k,v)}});
  for(const light of [true,false]){
   saveTheme(light);
   assert.equal(isLightMode(),light);
   assert.equal(saved.get(themeKey),light?'light':'dark');
  }
  Object.defineProperty(globalThis,'localStorage',{configurable:true,get(){throw new Error('blocked')}});
  saveTheme(true);
  assert.equal(isLightMode(),true);
  runInNewContext(themeInit,{document});
 }finally{
  if(priorStorage)Object.defineProperty(globalThis,'localStorage',priorStorage);
  else delete globalThis.localStorage;
  if(priorDocument)Object.defineProperty(globalThis,'document',priorDocument);
  else delete globalThis.document;
 }
});
