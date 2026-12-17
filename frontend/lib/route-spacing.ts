/** Presentation only. All distances here are screen pixels, never nautical miles. */
type Point = {x:number; y:number};
type Crossing = {offset:number; index:number};

// Intersect the normal at a sample with the nearest similarly directed segment.
// This works even if two ships have very different waypoint densities.
function crossSection(p:Point, tx:number, ty:number, path:Point[], reach:number) {
  let best: number | undefined;
  for (let k=1; k<path.length; k++) {
    const a=path[k-1], b=path[k];
    if (p.x<Math.min(a.x,b.x)-reach || p.x>Math.max(a.x,b.x)+reach ||
        p.y<Math.min(a.y,b.y)-reach || p.y>Math.max(a.y,b.y)+reach) continue;
    const dx=b.x-a.x, dy=b.y-a.y;
    const along=dx*tx+dy*ty;
    if (along<=0 || along*along < 0.5*(dx*dx+dy*dy)) continue;
    const t=((p.x-a.x)*tx+(p.y-a.y)*ty)/along;
    if (t < -1e-6 || t > 1+1e-6) continue;
    const offset=(a.y-p.y+t*dy)*tx-(a.x-p.x+t*dx)*ty;
    if (Math.abs(offset)<Math.abs(best??reach)) best=offset;
  }
  return best;
}

function spacingAt(p:Point,tx:number,ty:number,paths:Point[][],index:number,gap:number,anchor:number) {
  const lanes:Crossing[]=[{index,offset:0}];
  for(let j=0;j<paths.length;j++) {
    if(j===index) continue;
    const offset=crossSection(p,tx,ty,paths[j],gap*paths.length);
    if(offset!==undefined) lanes.push({index:j,offset});
  }
  if(lanes.length===1) return 0;
  // A small ordering bias prevents near-identical courses from swapping
  // colours on every tiny bend. Clearly separate routes retain their order.
  const rank=(c:Crossing)=>c.offset+2*(c.index===anchor?anchor/2:c.index);
  lanes.sort((a,b)=>rank(a)-rank(b) || a.index-b.index);
  // Subtract the desired spacing, then pool adjacent out-of-order offsets.
  // Only crowded groups move, and an optional baseline stays in place.
  const groups:{first:number;count:number;mean:number;fixed:boolean}[]=[];
  for (let k=0;k<lanes.length;k++) {
    let group={first:k,count:1,mean:lanes[k].offset-gap*k,fixed:lanes[k].index===anchor};
    while(groups.length && groups[groups.length-1].mean>group.mean) {
      const prev=groups.pop()!;
      const count=prev.count+group.count;
      const mean=prev.fixed?prev.mean:group.fixed?group.mean:
        (prev.mean*prev.count+group.mean*group.count)/count;
      group={first:prev.first,count,mean,fixed:prev.fixed||group.fixed};
    }
    groups.push(group);
  }
  const k=lanes.findIndex(c=>c.index===index);
  return groups.find(g=>k>=g.first && k<g.first+g.count)!.mean+gap*k;
}

/** Separate overlapping strokes after projection. Original paths are read-only. */
export function spaceVesselPaths(tracks:Point[][], baseline?:Point[]): Point[][] {
  if (tracks.length<2) return tracks;
  const paths=baseline?[...tracks,baseline]:tracks;
  const gap=baseline?7:8;
  return tracks.map((track,index)=>{
    if(track.length<2) return track;
    // Sample long straight legs too, so even a two-point path can fan out
    // from the exact port. Limit work at street-level zoom.
    const points=[track[0]], distance=[0];
    let total=0;
    for(let k=1;k<track.length;k++){
      const a=track[k-1], b=track[k], dx=b.x-a.x, dy=b.y-a.y;
      const length=Math.hypot(dx,dy);
      if(length===0) continue;
      const steps=Math.min(32,Math.max(1,Math.ceil(length/5)));
      const spans:number[]=[];
      if(length/steps>18) spans.push(18);
      for(let s=1;s<steps;s++) spans.push(length*s/steps);
      if(length/steps>18) spans.push(length-18);
      for(const span of spans){
        points.push({x:a.x+dx*span/length,y:a.y+dy*span/length});
        distance.push(total+span);
      }
      points.push(b);distance.push(total+=length);
    }
    if(!total) return track;
    const shifts=points.map((p,i)=>{
      if(i===0 || i===points.length-1) return {x:0,y:0};
      let before=i-1, after=i+1;
      while(before>0 && distance[i]-distance[before]<8) before--;
      while(after<points.length-1 && distance[after]-distance[i]<8) after++;
      const dx=points[after].x-points[before].x, dy=points[after].y-points[before].y;
      const len=Math.hypot(dx,dy);
      if(len<1e-6) return {x:0,y:0};
      const shift=spacingAt(p,dx/len,dy/len,paths,index,gap,baseline?tracks.length:-1);
      return {x:-dy/len*shift,y:dx/len*shift};
    });
    // Blend just the offsets at bends and lane changes. Do not smooth the
    // underlying track or move either endpoint.
    return points.map((p,i)=>{
      if(i===0 || i===points.length-1) return p;
      let x=0, y=0, weight=0;
      for(let j=Math.max(1,i-6);j<=Math.min(points.length-2,i+6);j++){
        const w=Math.max(0,14-Math.abs(distance[j]-distance[i]));
        x+=shifts[j].x*w; y+=shifts[j].y*w; weight+=w;
      }
      const taper=Math.min(1,distance[i]/18,(total-distance[i])/18);
      return {x:p.x+x/weight*taper,y:p.y+y/weight*taper};
    });
  });
}
