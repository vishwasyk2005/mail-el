'use client';

import {memo,useEffect,useId,useMemo,useRef,useState} from 'react';
import {ArrowUpRight,LocateFixed,Map as MapIcon,Maximize2,Minus,Plus,Route,X} from 'lucide-react';
import {api} from '../lib/types';
import {type FleetLane,type Point} from '../lib/fleet';

type Props={lanes:FleetLane[];chosen:FleetLane[];active:FleetLane;choose:(id:string)=>void;details:()=>void;plan?:()=>void};
const point=([lon,lat]:Point):Point=>[(lon-76.5)*.96,14.4-lat];
const line=(pts:Point[])=>'M'+pts.map(p=>point(p).map(c=>c.toFixed(4)).join(',')).join('L');
const offset:Record<string,[number,number]>={
 'Mundra':[-10,5],'Kandla':[9,-4],'Hazira':[9,4],'Jawaharlal Nehru Port':[10,4],
 'Mangaluru':[-10,4],'Kochi':[-10,4],'Chennai':[10,4],'Visakhapatnam':[10,4],'Tuticorin':[-9,11]
};
type Geo={features:{geometry:{type:string;coordinates:Point[][]|Point[][][]}}[]};
function coastline(geo:Geo){
 const polygons=geo.features.flatMap(({geometry:g})=>g.type==='Polygon'?[g.coordinates as Point[][]]:
  g.type==='MultiPolygon'?g.coordinates as Point[][][]:[]);
 return polygons.map(poly=>poly.map(r=>line(r)+'Z').join('')).join('');
}

function Network({lanes,chosen,active,choose,details,plan}:Props){
 const area=useRef<HTMLDivElement>(null);
 const [size,setSize]=useState({w:600,h:340});
 const [land,setLand]=useState('');
 const [offline,setOffline]=useState(false);
 const [scale,zoom]=useState(1);
 const [center,pan]=useState<Point>([0,0]);
 const [hover,setHover]=useState('');
 const drag=useRef<{x:number;y:number;center:Point;moved:boolean}|null>(null);
 const [wide,expand]=useState(false);
 const expanded=useRef<HTMLDialogElement>(null);
 const id=useId().replace(/:/g,'');
 const {w,h}=size;
 const px=Math.min(h/20,(w-106)/16.4)*scale;
 const view=([x,y]:Point):Point=>[w/2+(x-center[0])*px,h/2+(y-center[1])*px];
 const reset=()=>{zoom(1);pan([0,0])};
 useEffect(()=>{
  const node=area.current;
  if(!node)return;
  const observer=new ResizeObserver(([entry])=>{
   const {width,height}=entry.contentRect;
   if(width>100&&height>100)setSize({w:width,h:height});
  });
  observer.observe(node);
  return ()=>observer.disconnect();
 },[wide]);
 useEffect(()=>{
  let live=true;
  api<Geo>('map/land').then(g=>{
   if(live){const shape=coastline(g);setLand(shape);setOffline(!shape)}
  }).catch(()=>{if(live)setOffline(true)});
  return ()=>{live=false};
 },[]);
 useEffect(()=>{
  if(wide)expanded.current?.showModal();
 },[wide]);
 const {lines,ports}=useMemo(()=>{
  const ports=new Map<string,Point>();
  const lines=lanes.flatMap(l=>{
   const coords=l.trips[0].optimal_path;
   if(!coords||coords.length<2)return [];
   ports.set(l.origin,point(coords[0]));ports.set(l.destination,point(coords[coords.length-1]));
   return [{lane:l,d:line(coords)}];
  });
  return {lines,ports:Array.from(ports.entries())};
 },[lanes]);
 const focus=lines.find(l=>l.lane.id===active.id);
 const shown=lanes.find(l=>l.id===hover);
 const select=(key:string)=>{choose(key);setHover('');reset()};
 const content=<>
  <header><h3><MapIcon/>Route network</h3><span className="fn-legend"><i/>Selected<i/>Pilot<i/>Other</span>
   <button aria-label={wide?'Close expanded map':'Expand route map'} title={wide?'Close map':'Expand map'}
     onClick={()=>{if(wide)expanded.current?.close();else expand(true)}}>{wide?<X/>:<Maximize2/>}</button>
  </header>
  <div ref={area} className={'fn-map'+(scale>1?' zoomed':'')}>
   <svg viewBox={'0 0 '+w+' '+h} aria-label="Latest simulated Green Route for each Indian port pair. Select a route here or in the ranking." role="img"
    onPointerDown={event=>{drag.current={x:event.clientX,y:event.clientY,center,moved:false}}}
    onPointerMove={e=>{
     const d=drag.current;
     if(!d||scale<=1||!e.buttons)return;
     const dx=e.clientX-d.x,dy=e.clientY-d.y;
     if(!d.moved&&Math.hypot(dx,dy)<4)return;
     d.moved=true;
     e.currentTarget.setPointerCapture(e.pointerId);
     pan([Math.min(10,Math.max(-10,d.center[0]-dx/px)),Math.min(10,Math.max(-10,d.center[1]-dy/px))]);
    }}
    onPointerUp={()=>{if(drag.current&&!drag.current.moved)drag.current=null}}
    onPointerLeave={()=>{drag.current=null;setHover('')}} onPointerCancel={()=>{drag.current=null}}>
    <defs>
     <pattern id={id+'grid'} width="42" height="42" patternUnits="userSpaceOnUse">
      <path d="M42 0H0V42" stroke="#488dac" strokeWidth=".7" opacity=".27" fill="none"/>
      <circle cx="0" cy="0" r="1.6" fill="#59a2b3" opacity=".4"/>
     </pattern>
     <pattern id={id+'dots'} width="5" height="5" patternUnits="userSpaceOnUse" patternTransform={'scale('+(1/px)+')'}><circle cx="1" cy="1" r=".68" fill="#79a8b2" opacity=".24"/></pattern>
     <path id={id+'land'} d={land} fillRule="evenodd" vectorEffect="non-scaling-stroke"/>
    </defs>
    <rect width={w} height={h} fill={'url(#'+id+'grid)'}/>
    <g transform={`translate(${view([0,0]).join(' ')}) scale(${px})`} strokeLinejoin="round" strokeLinecap="round">
     {[42,26,12].map(width=><use key={width} href={'#'+id+'land'} strokeWidth={width} stroke="#23607c" opacity=".14" fill="none"/>)}
     <use href={'#'+id+'land'} fill="var(--land, #203940)" stroke="var(--coast, #54747c)" strokeWidth="1"/>
     <use href={'#'+id+'land'} fill={'url(#'+id+'dots)'}/>
     {[...lines.filter(l=>!chosen.includes(l.lane)&&l!==focus),
        ...lines.filter(l=>chosen.includes(l.lane)&&l!==focus),...(focus?[focus]:[])].map(({lane,d})=>{
      const isActive=active.id===lane.id;
      const isPilot=chosen.includes(lane);
      const stroke=isActive?'var(--optimal, #6df5c4)':lane.id===hover?'var(--attention, #f6e7b0)':isPilot?'var(--pilot, #6cbcff)':'var(--lane, #5a94b4)';
      return <g key={lane.id} fill="none">
       {isActive&&<path d={d} stroke={stroke} opacity=".2" strokeWidth="8" vectorEffect="non-scaling-stroke"/>}
       <path d={d} stroke={stroke} opacity={isActive||isPilot?1:.82} strokeWidth={isActive?3:isPilot?2:1.35} vectorEffect="non-scaling-stroke"/>
       {isActive&&<path className="fn-flow" d={d} stroke="#f0fff8" strokeWidth="1.7" strokeDasharray="4 13" vectorEffect="non-scaling-stroke"/>}
       <path d={d} stroke="transparent" strokeWidth="11" vectorEffect="non-scaling-stroke" style={{cursor:'pointer'}}
        onPointerEnter={()=>setHover(lane.id)} onPointerLeave={()=>setHover('')}
        onClick={()=>{if(!drag.current?.moved)select(lane.id)}}/>
      </g>;
     })}
    </g>
    <g pointerEvents="none">
     {!offline&&land&&([[77,16.35,'I N D I A'],[65,12,'Arabian Sea'],[88,11,'Bay of Bengal'],[81,7.2,'Sri Lanka']] as [number,number,string][]).map(([lon,lat,name])=>{
      const [x,y]=view(point([lon,lat]));
      if(x<56||x>w-63||y<15||y>h-12)return null;
      return <text className="fn-region" key={name} x={x} y={y} textAnchor="middle">{name}</text>;
     })}
     {ports.map(([name,xy])=>{
      const [x,y]=view(xy);
      if(x<0||x>w||y<0||y>h)return null;
      const label=name==='Jawaharlal Nehru Port'?'JNPT':name;
      const [preferred,dy]=offset[name]??[8,4];
      const margin=label.length*7+16;
      const dx=x>w-margin?-10:x<margin?10:preferred;
      const selected=name===active.origin||name===active.destination;
      return <g key={name} transform={'translate('+x+' '+y+')'} className={selected?'fn-highlight':'fn-port'}>
       {selected&&<circle r="11" fill="#71efc9" opacity=".2"/>}
       <circle r={selected?5.2:3.5} fill="var(--port-fill, #0b1e2c)" stroke="currentColor" strokeWidth="1.6"/>
       {selected&&<circle r="2.4" fill="currentColor"/>}
       <text x={dx} y={dx!==preferred?-7:dy} textAnchor={dx<0?'end':'start'}>{label}</text>
      </g>
     })}
    </g>
   </svg>
   <div className="fn-zoom">
    <button title="Zoom in" aria-label="Zoom in" disabled={scale>=4} onClick={()=>zoom(s=>Math.min(4,s+.5))}><Plus/></button>
    <button title="Zoom out" aria-label="Zoom out" disabled={scale<=1} onClick={()=>{if(scale<=1.5)reset();else zoom(s=>s-.5)}}><Minus/></button>
    <button title="Reset map" aria-label="Reset map" onClick={reset}><LocateFixed/></button>
   </div>
   <div className="fn-compass">N<svg viewBox="0 0 24 24"><path d="M12 1L20 22L12 17Z" fill="#6b9baa"/><path d="M12 1L4 22L12 17Z" fill="#e4fcff"/></svg></div>
   <span className="fn-caption">{offline?'Coastline unavailable':!land?'Loading coast…':shown?shown.origin+' → '+shown.destination:'Latest simulated paths'}</span>
  </div>
  <div className="fn-selected">
   <div><strong>{active.origin} → {active.destination}</strong><small>{active.full.count} {active.full.count===1?'trip':'trips'} · <b>{active.full.percent?.toFixed(2)}%</b> fuel saving</small></div>
   <button className="fn-detail" onClick={()=>{if(wide)expanded.current?.close();details()}}>View trips <ArrowUpRight/></button>
   <button className="fn-plan" disabled={!plan} onClick={()=>{if(wide)expanded.current?.close();plan?.()}} title="Plan this route at 12 kn in Green Route"><Route/>Plan route</button>
  </div>
 </>;
 return <article className="fi-card fn-network">
  {!wide&&content}
  {wide&&<dialog ref={expanded} aria-label="Expanded route network" onClose={()=>expand(false)}>{content}</dialog>}
 </article>;
}

export default memo(Network);
