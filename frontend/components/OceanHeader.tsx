'use client';
import {useEffect,useState} from 'react';
import {Activity, CircleHelp, Compass, Database, Expand, Leaf, Menu, Minimize, Moon, Network, Search, Server, Ship, Sun, X} from 'lucide-react';
import type {Mission} from '../lib/types';

export const NAV = [
 {id:'control', name:'Mission Control', short:'Overview', icon:Compass, caption:'Explore vessel positions, ports and ocean forecasts.'},
 {id:'route', name:'Green Route', short:'Green Route', icon:Leaf, caption:'Compare a baseline and an optimized passage at the same cruise speed.'},
 {id:'fleet', name:'Fleet Impact', short:'Fleet Impact', icon:Ship, caption:''},
 {id:'agents', name:'Agent Network', short:'Agents', icon:Network, caption:'Follow each step of a route calculation and inspect the findings.'},
 {id:'data', name:'Data Explorer', short:'Data', icon:Database, caption:'Check sources, record counts and availability before using a dataset.'},
 {id:'impact', name:'Mission Impact', short:'Impact', icon:Activity, caption:'Review modelled fuel and CO₂ savings from your route calculations.'},
 {id:'status', name:'System Status', short:'Status', icon:Server, caption:'Check the connection, forecast coverage and local datasets.'},
] as const;

export function currentView():Mission {
 const id=typeof window!=='undefined'&&new URLSearchParams(window.location.search).get('view');
 return NAV.find(n=>n.id===id)?.id??'control';
}

type Props={view:Mission; go:(v:Mission)=>void; connection:string; command:()=>void; context:()=>void; lightMode:boolean; toggleTheme:()=>void};
export default function OceanHeader({view,go,connection,command,context,lightMode,toggleTheme}:Props){
 const themeLabel=lightMode?'Switch to dark mode':'Switch to light mode';
 const [menu,setMenu]=useState(false);
 const [full,setFull]=useState(false);
 useEffect(()=>{
  const changed=()=>setFull(!!document.fullscreenElement);
  const close=(e:KeyboardEvent)=>{if(e.key==='Escape')setMenu(false)};
  document.addEventListener('fullscreenchange',changed);
  document.addEventListener('keydown',close);
  return ()=>{document.removeEventListener('fullscreenchange',changed);document.removeEventListener('keydown',close)};
 },[]);
 function visit(id:Mission){setMenu(false);go(id)}
 return <header className="ocean-header">
   <div className="header-frame">
    <button className="ocean-brand" onClick={()=>visit('control')} aria-label="Route Optimizer home">
      <img src="/favicon.svg?v=2" width={37} height={37} alt=""/><span>Route <span>Optimizer</span></span>
    </button>
    {menu&&<button className="nav-dismiss" aria-label="Close navigation" onClick={()=>setMenu(false)}/>}
    <nav aria-label="Main navigation" className={menu?'nav-open':''} id="main-nav">
     {NAV.map(({id,name,short,icon:Icon})=><button key={id} title={name} aria-label={name} aria-current={view===id?'page':undefined} onClick={()=>visit(id)}>
      <Icon size={17}/><span>{short}</span><b>{name}</b>
     </button>)}
    </nav>
    <div className="ocean-tools">
      <button className="event-state" title={`Mission event connection · ${connection}`} onClick={()=>visit('status')} data-online={connection==='CONNECTED'}>
       <i/>{connection==='CONNECTED'?'Connected':connection.toLowerCase()}
      </button>
      <button aria-label="Open ocean intelligence" title="Ocean intelligence (Ctrl + K)" onClick={()=>{setMenu(false);command()}}><Search size={18}/><kbd>Ctrl K</kbd></button>
      <button type="button" className="theme-switch" title={themeLabel} aria-label={themeLabel} onClick={toggleTheme}>
       {lightMode?<Moon size={18}/>:<Sun size={18}/>}
      </button>
      <button title="Operational context" aria-label="Operational context" onClick={()=>{setMenu(false);context()}}><CircleHelp size={18}/></button>
      <button title={full?'Exit fullscreen':'Fullscreen'} aria-label={full?'Exit fullscreen':'Presentation fullscreen'} onClick={()=>{if(document.fullscreenElement)document.exitFullscreen();else document.documentElement.requestFullscreen?.().catch(()=>{})}}>{full?<Minimize size={17}/>:<Expand size={17}/>}</button>
      <button className="nav-toggle" aria-label="Main menu" aria-expanded={menu} aria-controls="main-nav" onClick={()=>setMenu(!menu)}>{menu?<X size={21}/>:<Menu size={21}/>}</button>
    </div>
   </div>
 </header>
}
