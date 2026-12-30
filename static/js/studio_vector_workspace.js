/* Independent, testable geometry for the GOMZI vector workspace. */
(function(root) {
  'use strict';
  const valid = b => b && [b.left,b.top,b.width,b.height].every(Number.isFinite) && b.width >= 0 && b.height >= 0;
  function fitBounds(b,w,h,padding=48) {
    if(!valid(b)||![w,h,padding].every(Number.isFinite)||w<=0||h<=0||padding<0) throw Error('Invalid viewport bounds');
    const z=Math.max(.05,Math.min(64,Math.max(1,w-padding)/Math.max(1,b.width),Math.max(1,h-padding)/Math.max(1,b.height)));
    return [z,0,0,z,w/2-(b.left+b.width/2)*z,h/2-(b.top+b.height/2)*z];
  }
  function nearestSnap(moving, targets, zoom, tolerancePx=6) {
    if(!valid(moving)||!Number.isFinite(zoom)||zoom<=0||!Number.isFinite(tolerancePx)||tolerancePx<0) return {dx:0,dy:0,x:null,y:null};
    const limit=tolerancePx/zoom;
    const axes=(b,axis)=>axis==='x'?[b.left,b.left+b.width/2,b.left+b.width]:[b.top,b.top+b.height/2,b.top+b.height];
    function candidate(axis) {
      let delta=0,guide=null,best=limit+1;
      for(const b of targets.filter(valid)) for(const s of axes(moving,axis)) for(const t of axes(b,axis)) {
        const d=t-s;
        if(Math.abs(d)<=limit && Math.abs(d)<best){best=Math.abs(d);delta=d;guide=t;}
      }
      return {delta,guide};
    }
    const x=candidate('x'),y=candidate('y');
    return {dx:x.delta,dy:y.delta,x:x.guide,y:y.guide};
  }
  function alignOffsets(boxes,mode,reference) {
    if(!boxes.length||boxes.some(b=>!valid(b))) throw Error('Invalid selection bounds');
    const bounds=reference||{
      left:Math.min(...boxes.map(b=>b.left)),top:Math.min(...boxes.map(b=>b.top)),
      width:Math.max(...boxes.map(b=>b.left+b.width))-Math.min(...boxes.map(b=>b.left)),
      height:Math.max(...boxes.map(b=>b.top+b.height))-Math.min(...boxes.map(b=>b.top))
    };
    if(!valid(bounds)) throw Error('Invalid alignment bounds');
    const anchors={
      left:b=>b.left,center:b=>b.left+b.width/2,right:b=>b.left+b.width,
      top:b=>b.top,middle:b=>b.top+b.height/2,bottom:b=>b.top+b.height
    };
    const fn=anchors[mode];if(!fn)throw Error('Unknown alignment');
    const horizontal=['left','center','right'].includes(mode);
    return boxes.map(b=>({dx:horizontal?fn(bounds)-fn(b):0,dy:horizontal?0:fn(bounds)-fn(b)}));
  }
  function gradientGeometry(w,h,angle,type='linear') {
    if(![w,h,angle].every(Number.isFinite)||w<=0||h<=0)throw Error('Invalid gradient geometry');
    const x=w/2,y=h/2;
    if(type==='radial')return {x1:x,y1:y,r1:0,x2:x,y2:y,r2:Math.hypot(w,h)/2};
    if(type!=='linear')throw Error('Unsupported gradient');
    const a=angle*Math.PI/180,dx=Math.cos(a),dy=Math.sin(a);
    const extent=(Math.abs(dx)*w+Math.abs(dy)*h)/2;
    return {x1:x-extent*dx,y1:y-extent*dy,x2:x+extent*dx,y2:y+extent*dy};
  }
  const api={fitBounds,nearestSnap,alignOffsets,gradientGeometry};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;
  else root.GomziVectorWorkspace=api;
})(typeof window!=='undefined'?window:globalThis);
