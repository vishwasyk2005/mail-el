/** Decorative maritime vignettes. No chart or observation data. */
export type Scene = 'ship' | 'port' | 'buoy' | 'leaf' | 'rupee';
export default function OceanArt({scene}:{scene:Scene}) {
 return <svg className={`sea-art art-${scene}`} viewBox="0 0 148 90" fill="none" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
   <circle cx="91" cy="48" r="35" fill="currentColor" fillOpacity=".075" strokeOpacity=".13"/>
   <circle cx="91" cy="48" r="43" strokeDasharray="2 6" opacity=".24"/>
   <path d="M25 43h16m-10-5h16m74 2h13m-8-5h14M17 61h128" opacity=".3"/>
   <path d="M40 29q4-1 6 3 2-4 6-4m58-10q4-1 6 3 2-4 6-4" opacity=".65"/>
   <g strokeWidth="1.4">
    {scene==='rupee'&&<>
     <circle cx="97" cy="36" r="24" fill="currentColor" fillOpacity=".12"/>
     <circle cx="97" cy="36" r="20" opacity=".55"/>
     <path d="M90 25h15m-15 6h15m-14-6h4a6.5 6.5 0 0 1 0 13h-4l11 10" strokeWidth="2.4"/>
     <path d="M50 46v12c0 5 29 5 29 0V46m-29 6c0 5 29 5 29 0"/>
     <ellipse cx="64.5" cy="46" rx="14.5" ry="4" fill="currentColor" fillOpacity=".2"/>
     <path d="M64 22v10m-5-5h10m59 16v8m-4-4h8"/>
    </>}
    {scene==='ship'&&<>
     <path d="M45 47V30h11v17m-14-17v-5h17v5zM50 25V14m-4 6h8M62 46V35h14v10m3 0V35h14v10m3 0V35h14v6M79 35v-9h14v9m3 0v-9h14v9"/>
     <path d="M39 46h61l8-5h23l-9 12-7 9H49z" fill="currentColor" fillOpacity=".17"/>
     <path d="m49 57 69-1m-10-9h8M48 34h5m-5 4h5"/><path d="M65 38h8m9 0h8m9 0h8m-25-9h8m9 0h8" opacity=".52"/>
    </>}
    {scene==='port'&&<>
     <path d="M77 58V21h6v37M77 21l3-9 3 9M47 30l33-18 41 18M45 30h79v5H45zM111 35v12m5-12v12M104 47h19v10h-19zM43 57V43h27v14M49 43v14m6-14v14m6-14v14m30-22v7H80M36 57h98v4H36z"/>
     <path d="m77 38-6 19m12-19 9 19M49 30l6 5 6-5 6 5 6-5 6 5 6-5 6 5 6-5 6 5 6-5 6 5" opacity=".58"/>
    </>}
    {scene==='buoy'&&<>
     <path d="M83 31a10 10 0 0 1 0-14m14 0a10 10 0 0 1 0 14M78 36a17 17 0 0 1 0-24m24 0a17 17 0 0 1 0 24"/>
     <circle cx="90" cy="24" r="3" fill="currentColor"/>
     <path d="M90 27v8m-7 0h14v5H83zm2 5-6 14h22l-6-14-13 14m3-14 13 14M69 54h42l-5 8H74z" fill="currentColor" fillOpacity=".15"/>
     <path d="M53 44h15m-10-6h9m44 7h19m-86 7h14" opacity=".6"/>
    </>}
    {scene==='leaf'&&<>
     <path d="M78 55Q69 27 96 23q15-2 21-9 3 44-32 41M75 57q2-21-25-23 3 22 25 23" fill="currentColor" fillOpacity=".14"/>
     <path d="M74 61q11-16 32-31M87 46l-1-11m1 11 13-1m-24 13L61 45M55 23v9m-4-5h8m63 15v12m-6-6h12"/>
    </>}
   </g>
   {[0,6,12,18,24].map((y,i)=><path key={i} transform={`translate(${i%2?-12:0} ${y})`} d="M12 65q11-5 22-1t22-1 22 0 22 1 22 0 22 0" opacity={.68-i*.13}/>)}
 </svg>
}
