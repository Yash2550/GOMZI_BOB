/* GOMZI vector operations. Exact straight-edge geometry (not curve approximation),
 * editable Fabric objects, and explicit refusal of unsupported input. */
(() => {
  'use strict';
  const fail = m => { throw Error(m); };
  const sub=(a,b)=>({x:a.x-b.x,y:a.y-b.y});
  const cross=(a,b)=>a.x*b.y-a.y*b.x;
  const dot=(a,b)=>a.x*b.x+a.y*b.y;
  const lerp=(a,b,t)=>({x:a.x+(b.x-a.x)*t,y:a.y+(b.y-a.y)*t});
  const dist=(a,b)=>Math.hypot(a.x-b.x,a.y-b.y);
  const area=p=>p.reduce((s,a,i)=>s+cross(a,p[(i+1)%p.length]),0)/2;
  function inside(p, poly) {
    let yes=false;
    for(let i=0,j=poly.length-1;i<poly.length;j=i++){
      const a=poly[i],b=poly[j];
      if((a.y>p.y)!==(b.y>p.y)&&p.x<(b.x-a.x)*(p.y-a.y)/(b.y-a.y)+a.x)yes=!yes;
    }
    return yes;
  }
  function cleanRing(p,eps=1e-7) {
    p=p.filter((a,i)=>!i||dist(a,p[i-1])>eps);
    if(p.length>1&&dist(p[0],p[p.length-1])<=eps)p.pop();
    if(p.length<3||Math.abs(area(p))<=eps*eps)fail('Shape has no enclosed area.');
    return p;
  }
  function intersections(a,b,c,d,eps) {
    const r=sub(b,a),s=sub(d,c),q=sub(c,a),rx=cross(r,s);
    const rr=dot(r,r),ss=dot(s,s), tol=eps*Math.max(Math.sqrt(rr),Math.sqrt(ss));
    if(Math.abs(rx)>tol){
      const t=cross(q,s)/rx,u=cross(q,r)/rx;
      return t>=-eps&&t<=1+eps&&u>=-eps&&u<=1+eps?[[Math.max(0,Math.min(1,t)),Math.max(0,Math.min(1,u))]]:[];
    }
    if(Math.abs(cross(q,r))>tol)return [];
    const out=[];
    for(const t of [0,1]){const u=dot(sub(lerp(a,b,t),c),s)/ss;if(u>=-eps&&u<=1+eps)out.push([t,Math.max(0,Math.min(1,u))]);}
    for(const u of [0,1]){const t=dot(sub(lerp(c,d,u),a),r)/rr;if(t>=-eps&&t<=1+eps)out.push([Math.max(0,Math.min(1,t)),u]);}
    return out;
  }
  function checkSimple(p,eps) {
    for(let i=0;i<p.length;i++)for(let j=i+2;j<p.length;j++){
      if(i===0&&j===p.length-1)continue;
      if(intersections(p[i],p[(i+1)%p.length],p[j],p[(j+1)%p.length],eps).length)fail('Self-intersecting shapes are not supported.');
    }
  }
  function booleanRings(a,b,mode) {
    if(!['union','intersection','difference','xor'].includes(mode))fail('Unknown boolean operation.');
    const all=[...a,...b];if(all.length>500||all.some(p=>!Number.isFinite(p.x)||!Number.isFinite(p.y)))fail('Select two simple shapes with at most 500 total points.');
    const span=Math.max(1,...all.map(p=>Math.max(Math.abs(p.x),Math.abs(p.y)))),eps=span*1e-9;
    a=cleanRing(a,eps);b=cleanRing(b,eps);checkSimple(a,eps);checkSimple(b,eps);
    const edges=p=>p.map((v,i)=>({a:v,b:p[(i+1)%p.length],ts:[0,1]}));
    const ea=edges(a),eb=edges(b);
    for(const e of ea)for(const f of eb)for(const [t,u] of intersections(e.a,e.b,f.a,f.b,eps)){e.ts.push(t);f.ts.push(u);}
    const result=(p)=>{const x=inside(p,a),y=inside(p,b);return mode==='union'?x||y:mode==='intersection'?x&&y:mode==='difference'?x&&!y:x!==y;};
    const snap=p=>Math.round(p.x/eps)+','+Math.round(p.y/eps);
    const map=new Map();
    for(const e of [...ea,...eb]){
      const ts=e.ts.sort((x,y)=>x-y).filter((t,i,l)=>i===0||t-l[i-1]>1e-10);
      for(let i=1;i<ts.length;i++){
        let x=lerp(e.a,e.b,ts[i-1]),y=lerp(e.a,e.b,ts[i]);const l=dist(x,y);
        if(l<=eps*4)continue;
        const m=lerp(x,y,.5),d=Math.min(l*.001,eps*8),n={x:-(y.y-x.y)/l*d,y:(y.x-x.x)/l*d};
        const left=result({x:m.x+n.x,y:m.y+n.y}),right=result({x:m.x-n.x,y:m.y-n.y});
        if(left===right)continue;
        if(!left)[x,y]=[y,x];
        const k=snap(x)+'|'+snap(y);map.set(k,{x,y,k});
      }
    }
    const rings=[];const remaining=new Map(map);
    while(remaining.size){
      const start=remaining.values().next().value,ring=[start.x];let e=start;
      while(true){
        remaining.delete(e.k);
        if(snap(e.y)===snap(start.x))break;
        ring.push(e.y);
        const next=[...remaining.values()].filter(n=>snap(n.x)===snap(e.y));
        if(next.length!==1)fail('Ambiguous touching geometry. Separate the shapes slightly and retry.');
        e=next[0];if(ring.length>2000)fail('Complex geometry.');
      }
      rings.push(cleanRing(ring,eps));
    }
    return rings;
  }
  function worldRing(o,outline=false) {
    if(o.clipPath||o.shadow||(!outline&&(o.stroke&&o.strokeWidth>0||typeof o.fill!=='string'||!o.fill||o.fill==='transparent')))fail('Use solid filled, unclipped shapes without outlines.');
    let p;
    if(o.type==='rect'&&!o.rx&&!o.ry){const x=o.width/2,y=o.height/2;p=[{x:-x,y:-y},{x:x,y:-y},{x:x,y:y},{x:-x,y:y}];}
    else if(o.type==='polygon')p=o.points.map(a=>sub(a,o.pathOffset));
    else if(o.type==='path'&&o.path.every(c=>['M','L','Z'].includes(c[0]))&&o.path.filter(c=>c[0]==='M').length===1&&o.path.at(-1)[0]==='Z')p=o.path.filter(c=>c[0]!=='Z').map(c=>sub({x:c[1],y:c[2]},o.pathOffset));
    else fail('Select a rectangle, polygon or single closed straight-line path. Curves are not converted silently.');
    return cleanRing(p.map(v=>fabric.util.transformPoint(new fabric.Point(v.x,v.y),o.calcTransformMatrix())));
  }
  function pathFromRings(rings,opts={}) {
    const d=rings.map(r=>'M '+r.map((p,i)=>(i?'L ':'')+p.x+' '+p.y).join(' ')+' Z').join(' ');
    return new fabric.Path(d,{strokeWidth:0,fillRule:'evenodd',assetType:'native_vector',...opts});
  }
  function offsetRing(p,d) {
    const sign=Math.sign(area(p));if(!Number.isFinite(d)||!d||Math.abs(d)>5000)fail('Enter a valid offset.');
    for(let i=0;i<p.length;i++)if(cross(sub(p[(i+1)%p.length],p[i]),sub(p[(i+2)%p.length],p[(i+1)%p.length]))*sign<=1e-7)fail('Contour currently supports strictly convex polygons.');
    const lines=p.map((a,i)=>{const b=p[(i+1)%p.length],v=sub(b,a),l=dist(a,b),n={x:sign*v.y/l*d,y:-sign*v.x/l*d};return {a:{x:a.x+n.x,y:a.y+n.y},v};});
    const out=lines.map((q,i)=>{const r=lines[(i+lines.length-1)%lines.length],t=cross(sub(q.a,r.a),q.v)/cross(r.v,q.v);return {x:r.a.x+r.v.x*t,y:r.a.y+r.v.y*t};});
    if(d<0&&out.some(v=>lines.some(l=>cross(l.v,sub(v,l.a))*sign< -1e-6)))fail('Inset is too large for the shape.');
    return cleanRing(out);
  }
  const selection=c=>c.getActiveObjects().filter(o=>!o.excludeFromExport);
  const clone=o=>new Promise((resolve,reject)=>{try{o.clone(x=>x?resolve(x):reject(Error('Clone failed.')),window.CANONICAL_CANVAS_PROPS||['name','assetType','layerCategory']);}catch(e){reject(e);}});
  function unlocked(o){if(o.locked||o.isLockedArtwork||o.isProtectedBrandLogo||o.lockMovementX||o.lockMovementY)fail('Unlock the selected artwork before applying an effect.');}
  function sort(c,objects){return objects.slice().sort((a,b)=>c.getObjects().indexOf(a)-c.getObjects().indexOf(b));}
  function requireCount(c,n){const s=sort(c,selection(c));if(s.length!==n)fail('Select exactly '+n+' object'+(n===1?'':'s')+'.');s.forEach(unlocked);return s;}
  function commit(c,selected,add,remove=[],update=()=>{},insertAt=null) {
    const index=Math.max(0,...selected.map(o=>c.getObjects().indexOf(o)));
    const prev=typeof isHistoryLocked==='undefined'?false:isHistoryLocked;
    if(typeof pushCanvasHistory==='function')pushCanvasHistory();
    if(typeof isHistoryLocked!=='undefined')isHistoryLocked=true;
    try {
      c.discardActiveObject();update();remove.forEach(o=>c.remove(o));
      if(!c._vectorSource)c._vectorSource={kind:"GOMZI vector design",warnings:[]};
      const at=Math.max(0,Math.min(insertAt===null?index:insertAt,c.getObjects().length));
      add.forEach((o,i)=>c.insertAt(o,at+i,false));
      if(add.length===1)c.setActiveObject(add[0]);
      else if(add.length>1)c.setActiveObject(new fabric.ActiveSelection(add,{canvas:c}));
      c.requestRenderAll();
    } finally {if(typeof isHistoryLocked!=='undefined')isHistoryLocked=prev;}
    if(typeof pushCanvasHistory==='function')pushCanvasHistory();
    if(typeof setSaveStatus==='function')setSaveStatus('unsaved');
    if(typeof refreshLayersList==='function')refreshLayersList();
    window.gomziProV2?.refreshAll();
  }
  function boolean(c,mode) {
    const [a,b]=requireCount(c,2),rings=booleanRings(worldRing(a),worldRing(b),mode);
    if(!rings.length)fail('The result is empty; original shapes kept.');
    const o=pathFromRings(rings,{fill:a.fill,name:'Shape '+mode,layerCategory:'Vector effects'});
    commit(c,[a,b],[o],[a,b]);return o;
  }
  function regionFill(c,fill) {
    const items=sort(c,selection(c));if(![1,2].includes(items.length))fail('Select one closed outline or two overlapping closed shapes.');
    items.forEach(unlocked);
    const p=worldRing(items[0],true);
    const rings=items.length===1?[p]:booleanRings(p,worldRing(items[1],true),'intersection');
    if(!rings.length)fail('No enclosed overlap to fill.');
    const result=pathFromRings(rings,{fill,name:'Filled region',layerCategory:'Vector effects'});
    commit(c,items,[result],[],()=>{},Math.max(...items.map(o=>c.getObjects().indexOf(o)))+1);return result;
  }
  function contour(c,d) {
    const [o]=requireCount(c,1),r=offsetRing(worldRing(o),d);
    const x=pathFromRings([r],{fill:o.fill,name:'Editable contour',layerCategory:'Vector effects'});
    // Outer contour sits immediately beneath the source; inward contour above it.
    commit(c,[o],[x],[],()=>{},c.getObjects().indexOf(o)+(d>0?0:1));
    return x;
  }
  async function clip(c) {
    const [content,mask]=requireCount(c,2);
    if(!['rect','circle','ellipse','polygon','path'].includes(mask.type)||mask.clipPath||content.clipPath)fail('Use an unclipped shape above an unclipped artwork object.');
    const matrix=mask.calcTransformMatrix().slice(),doc=c._activeDocId,h=typeof historyIndex==='undefined'?0:historyIndex;
    const cp=await clone(mask);
    if(c._activeDocId!==doc||(typeof historyIndex!=='undefined'&&historyIndex!==h)||!c.getObjects().includes(content)||!c.getObjects().includes(mask))fail('Document changed; retry.');
    fabric.util.applyTransformToObject(cp,matrix);cp.set({absolutePositioned:true,fill:'#000',stroke:null,strokeWidth:0,opacity:1,shadow:null});
    commit(c,[content,mask],[],[mask],()=>{content.set({clipPath:cp,dirty:true});content.setCoords();});
    c.setActiveObject(content);c.requestRenderAll();return content;
  }
  function releaseClip(c) {
    const [o]=requireCount(c,1);if(!o.clipPath||!o.clipPath.absolutePositioned)fail('Select artwork with a GOMZI absolute clip.');
    const mask=o.clipPath;mask.set({absolutePositioned:false,fill:'rgba(0,0,0,0)',stroke:'#788D43',strokeWidth:1,name:'Released clip shape',evented:true,selectable:true});
    commit(c,[o],[mask],[],()=>o.set({clipPath:null,dirty:true}));return mask;
  }
  async function blend(c,steps) {
    const [a,b]=requireCount(c,2);
    if(!Number.isInteger(steps)||steps<1||steps>30)fail('Enter 1–30 intermediate objects.');
    // Corresponding vertex interpolation in world space, avoiding grouped transforms.
    const pa=worldRing(a),pb=worldRing(b);if(pa.length!==pb.length)fail('Blend needs corresponding shapes with the same number of vertices.');
    const ca=new fabric.Color(a.fill).getSource(),cb=new fabric.Color(b.fill).getSource();
    const items=[];for(let i=1;i<=steps;i++){
      const t=i/(steps+1),v=ca.map((n,j)=>n+(cb[j]-n)*t);
      items.push(pathFromRings([pa.map((p,j)=>lerp(p,pb[j],t))],{fill:'rgba('+v.slice(0,3).map(Math.round).join(',')+','+v[3]+')',opacity:a.opacity+(b.opacity-a.opacity)*t,name:'Blend '+i,layerCategory:'Vector effects'}));
    }
    commit(c,[a,b],items);return items;
  }
  function distribute(c,axis){
    const items=selection(c);if(items.length<3)fail('Select at least three objects.');items.forEach(unlocked);
    const sorted=items.map(o=>({o,p:o.getCenterPoint()})).sort((a,b)=>a.p[axis]-b.p[axis]);
    const lo=sorted[0].p[axis],hi=sorted.at(-1).p[axis];
    commit(c,items,[],[],()=>sorted.forEach(({o,p},i)=>{p[axis]=lo+(hi-lo)*i/(sorted.length-1);o.setPositionByOrigin(p,'center','center');o.setCoords();}));
  }
  function regular(c,sides,star){
    if(!Number.isInteger(sides)||sides<3||sides>32)fail('Use 3–32 points.');
    const n=star?sides*2:sides,pts=Array.from({length:n},(_,i)=>{const a=-Math.PI/2+i*Math.PI*2/n,r=star&&i%2?45:95;return {x:Math.cos(a)*r,y:Math.sin(a)*r};});
    const o=new fabric.Polygon(pts,{left:(c._logicalWidth||c.getWidth())/2,top:(c._logicalHeight||c.getHeight())/2,originX:'center',originY:'center',fill:'#788D43',strokeWidth:0,name:star?'Star':'Polygon',assetType:'native_vector'});
    commit(c,[],[o]);return o;
  }
  async function textPath(c) {
    const [a,b]=requireCount(c,2),t=[a,b].find(o=>['i-text','text','textbox'].includes(o.type)),p=[a,b].find(o=>o.type==='path');
    if(!t||!p||t.path||p.clipPath)fail('Select one editable text object and one path.');
    // Fabric text-on-path uses path-local dimensions, match the source transform.
    if(p.skewX||p.skewY||p.flipX||p.flipY||Math.abs(p.scaleX-p.scaleY)>1e-6)fail('Text-on-path needs an unskewed path with uniform scaling.');
    const matrix=p.calcTransformMatrix().slice(),center=p.getCenterPoint(),doc=c._activeDocId,rev=typeof historyIndex==='undefined'?0:historyIndex;
    const q=await clone(p);
    if(doc!==c._activeDocId||(typeof historyIndex!=='undefined'&&rev!==historyIndex))fail('Document changed; retry.');
    q.set({left:0,top:0,scaleX:1,scaleY:1,angle:0,skewX:0,skewY:0,stroke:null,fill:null,strokeWidth:0});
    // Text remains editable; original curve is retained as a separate object.
    const newText=new fabric.IText(t.text,{fontFamily:t.fontFamily,fontSize:t.fontSize,fontWeight:t.fontWeight,fontStyle:t.fontStyle,fill:t.fill,styles:t.styles,path:q,pathSide:'left',pathAlign:'baseline',pathStartOffset:0,name:t.name||'Text on path',assetType:'editable_text',isNativeVectorText:true});
    fabric.util.applyTransformToObject(newText,matrix);newText.setPositionByOrigin(center,'center','center');newText.setCoords();
    commit(c,[a,b],[newText],[t]);return newText;
  }
  function envelope(c,topShift,bottomShift) {
    const [o]=requireCount(c,1),p=worldRing(o);
    if(![topShift,bottomShift].every(x=>Number.isFinite(x)&&Math.abs(x)<=5000))fail('Invalid envelope displacement.');
    const lo=Math.min(...p.map(v=>v.y)),hi=Math.max(...p.map(v=>v.y));
    const q=p.map(v=>({x:v.x+topShift+(bottomShift-topShift)*(v.y-lo)/(hi-lo),y:v.y}));
    const x=pathFromRings([q],{fill:o.fill,opacity:o.opacity,name:'Polygon envelope',layerCategory:'Vector effects'});
    commit(c,[o],[x],[o]);return x;
  }
  function extrude(c,dx,dy,fill) {
    const [o]=requireCount(c,1),p=worldRing(o);
    if(![dx,dy].every(v=>Number.isFinite(v)&&Math.abs(v)<=5000)||(!dx&&!dy))fail('Invalid extrusion offset.');
    const shifted=p.map(v=>({x:v.x+dx,y:v.y+dy}));
    const items=[pathFromRings([shifted],{fill,name:'Extrusion back'})];
    // Build actual side polygons; the source stays editable on top.
    const sign=Math.sign(area(p));
    for(let i=0;i<p.length;i++){
      const j=(i+1)%p.length,edge=sub(p[j],p[i]);
      if(cross(edge,{x:dx,y:dy})*sign< -1e-6)
        items.push(pathFromRings([[p[i],p[j],shifted[j],shifted[i]]],{fill,name:'Extrusion side'}));
    }
    commit(c,[o],items,[],()=>{},c.getObjects().indexOf(o));return items;
  }
  function preflight(c) {
    const w=c._logicalWidth||c.getWidth(),h=c._logicalHeight||c.getHeight();
    const issues=[];let raster=0,text=0,vector=0;
    function visit(o) {
      if(o.excludeFromExport||!o.visible)return;
      if(o.type==='group'){o.getObjects().forEach(visit);return;}
      if(o.type==='image'){
        raster++;
        const ppiX=o.width/(o.getScaledWidth()/w*(c._physicalWidthMm||w*25.4/96)/25.4);
        const ppiY=o.height/(o.getScaledHeight()/h*(c._physicalHeightMm||h*25.4/96)/25.4);
        if(Math.min(ppiX,ppiY)<300)issues.push((o.name||'Image')+': estimated raster resolution below 300 PPI');
      } else if(['i-text','text','textbox'].includes(o.type)){text++;if(o.path)issues.push((o.name||'Text')+': text on path — verify export in destination application');}
      else vector++;
    }
    c.getObjects().forEach(o=>{
      if(o.excludeFromExport||!o.visible)return;
      const b=o.getBoundingRect(true,true);if(b.left<-.5||b.top<-.5||b.left+b.width>w+.5||b.top+b.height>h+.5)issues.push((o.name||o.type)+': extends outside trim');
      visit(o);
    });
    if(c._vectorSource?.warnings?.length)issues.push(...c._vectorSource.warnings);
    return {raster,text,vector,issues,widthMm:c._physicalWidthMm,heightMm:c._physicalHeightMm};
  }
  window.GomziVectorOps={regionFill,envelope,extrude,preflight,area,booleanRings,offsetRing,worldRing,pathFromRings,boolean,contour,clip,releaseClip,blend,distribute,regular,textPath};
})();
