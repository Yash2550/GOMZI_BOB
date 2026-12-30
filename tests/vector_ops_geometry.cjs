// Real vendored Fabric models + actual vector geometry, using a small DOM shim.
// Does not assert that the full browser or backend runs.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),path=require('node:path');
const {createCanvas}=require('@napi-rs/canvas');
const root=path.resolve(__dirname,'..');
const makeCtx=c=>new Proxy(c,{get(t,k){const v=t[k];return typeof v==='function'?v.bind(t):v},set(t,k,v){t[k]=k==='textBaseline'&&v==='alphabetical'?'alphabetic':v;return true}});
const doc={documentElement:{style:{}},defaultView:{getComputedStyle(){return{}},devicePixelRatio:1},
 createElement(tag){return tag==='canvas'?{style:{},getContext:()=>makeCtx(createCanvas(1,1).getContext('2d'))}:{style:{},getElementsByTagName:()=>[]}},
 createElementNS(ns,t){return this.createElement(t)},getElementsByTagName:()=>[]};
doc.implementation={createHTMLDocument:()=>doc};
const ctx={document:doc,window:{document:doc,devicePixelRatio:1,setTimeout,clearTimeout,navigator:{userAgent:'node'}},Document:function(){},HTMLDocument:function(){},Element:function(){},console,setTimeout,clearTimeout,historyIndex:1,isHistoryLocked:false};
ctx.window.window=ctx.window;vm.createContext(ctx);
for(const name of ['vendor/fabric-5.3.0.min.js','studio_vector_ops.js'])vm.runInContext(fs.readFileSync(path.join(root,'static/js',name),'utf8'),ctx);
const f=ctx.fabric,v=ctx.window.GomziVectorOps;
const rect=(x,y,w,h)=>[{x,y},{x:x+w,y},{x:x+w,y:y+h},{x,y:y+h}];
const close=(a,b)=>assert.ok(Math.abs(a-b)<1e-5,a+' != '+b);
const surface=r=>r.reduce((s,p)=>s+v.area(p),0);
for(const [mode,want] of Object.entries({union:150,intersection:50,difference:50,xor:100})){
 close(surface(v.booleanRings(rect(0,0,10,10),rect(5,0,10,10),mode)),want);
 console.log('PASS: boolean '+mode+' (overlap and collinear edges)');
}
close(surface(v.booleanRings(rect(0,0,10,10),rect(2,2,4,4),'difference')),84);
assert.equal(v.booleanRings(rect(0,0,10,10),rect(20,0,10,10),'intersection').length,0);
close(surface(v.booleanRings(rect(0,0,10,10),rect(20,0,10,10),'union')),200);
close(surface(v.booleanRings(rect(0,0,10,10),rect(0,0,10,10),'union')),100);
assert.equal(v.booleanRings(rect(0,0,10,10),rect(0,0,10,10),'difference').length,0);
close(surface(v.booleanRings(rect(0,0,10,10),rect(10,0,10,10),'union')),200);
console.log('PASS: hole, disjoint, identical and touching edge cases');
close(Math.abs(v.area(v.offsetRing(rect(0,0,10,10),2))),196);
close(Math.abs(v.area(v.offsetRing(rect(0,0,10,10),-2))),36);
assert.throws(()=>v.offsetRing(rect(0,0,10,10),-8),/too large/);
console.log('PASS: positive/negative convex offsets and collapsed inset rejection');
const box=(x,y,w,h,fill='#788d43',other={})=>new f.Rect({left:x,top:y,width:w,height:h,fill,strokeWidth:0,...other});
const o=box(100,100,40,30,'#788d43',{angle:37,scaleX:1.5,scaleY:.8});
close(Math.abs(v.area(v.worldRing(o))),1440);
assert.throws(()=>v.worldRing(new f.Circle({radius:10})),/Select|solid/);
assert.throws(()=>v.worldRing(box(0,0,10,10,'red',{stroke:'blue',strokeWidth:2})),/outlines/);
console.log('PASS: transformed Fabric rectangle and unsupported shapes fail safely');
// Canvas adapter tests production object operations. UI/history bindings are tested
// separately by the browser harness; Fabric geometry, serialization and rendering are real.
function scene(objects){
 const arr=objects.slice();let selected=objects.slice();
 return {_activeDocId:'test',_logicalWidth:800,_logicalHeight:530,_physicalWidthMm:200,_physicalHeightMm:130,
  getObjects:()=>arr,getActiveObjects:()=>selected,discardActiveObject(){selected=[]},
  setActiveObject(o){selected=[o]},insertAt(o,i){arr.splice(i,0,o)},
  remove(o){const i=arr.indexOf(o);if(i>=0)arr.splice(i,1)},requestRenderAll(){},
  getWidth:()=>800,getHeight:()=>530};
}
const ellipse=new f.Ellipse({left:150,top:40,rx:50,ry:25,angle:30,fill:'#345522',strokeWidth:0});
const conv=scene([ellipse]),before=ellipse.getCenterPoint(),curve=v.toCurves(conv);
assert.equal(curve.type,'path');assert.equal(curve.path.filter(x=>x[0]==='C').length,4);
close(curve.getCenterPoint().x,before.x);close(curve.getCenterPoint().y,before.y);
const ring=v.approximateRing(curve,.2);assert.ok(Math.abs(Math.abs(v.area(ring))-Math.PI*50*25)<40);
const curved=scene([ellipse,new f.Circle({left:160,top:60,radius:30,fill:'#345522',strokeWidth:0})]);
const result=v.curveBoolean(curved,'union',.5);assert.equal(curved.getObjects().length,3);assert.equal(result.type,'path');
assert.throws(()=>v.curveBoolean(scene([ellipse,ellipse]),'union',0),/Tolerance/);
const comp=scene([box(0,0,40,40),box(10,10,20,20)]);assert.equal(v.compound(comp).path.filter(x=>x[0]==='M').length,2);
console.log('PASS: editable cubic shape conversion, transformed curved approximation, non-destructive curved boolean, compound path');
const c=scene([box(40,48,120,75),box(100,70,120,75,'#d5b571')]);
const union=v.boolean(c,'union');assert.equal(c.getObjects().length,1);assert.equal(union.type,'path');assert.match(union.toSVG(),/fill-rule: evenodd/);
const region=scene([box(0,0,10,10,'#fff'),box(5,0,10,10,'#fff')]);const filled=v.regionFill(region,'#203520');assert.equal(region.getObjects().length,3);close(Math.abs(v.area(v.worldRing(filled))),50);
const q=scene([box(310,65,100,80,'#789b32')]);const contour=v.contour(q,12);
assert.equal(q.getObjects()[0],contour);assert.equal(q.getObjects().length,2);contour.set('fill','#c8d7a2');
const b=scene([box(500,45,70,70,'#2d492a'),box(680,85,100,55,'#d8ad55')]);const blend=v.blend(b,3);
(async()=>{
 const bs=await blend;assert.equal(bs.length,3);assert.equal(b.getObjects().length,5);
 const e=scene([box(55,270,130,70,'#788d43')]);const extrusion=v.extrude(e,25,24,'#344a21');assert.equal(e.getObjects().length,extrusion.length+1);
 const en=scene([box(315,270,105,90,'#b37932')]);const envelope=v.envelope(en,30,-15);assert.equal(en.getObjects().length,1);assert.equal(envelope.type,'path');
 const r=scene([]);const star=v.regular(r,7,true);assert.equal(star.points.length,14);star.set({left:645,top:320,fill:'#788d43'});
 const clippedScene=scene([box(35,400,160,100,'#789b32'),box(70,420,90,50,'#d5b571')]);
 const clipped=await v.clip(clippedScene);assert.equal(clippedScene.getObjects().length,1);assert.equal(clipped.clipPath.absolutePositioned,true);assert.match(clipped.toSVG(),/clipPath/);
 const restored=v.releaseClip(clippedScene);assert.equal(clippedScene.getObjects().length,2);assert.equal(clipped.clipPath,null);assert.equal(restored.absolutePositioned,false);
 const d=scene([box(10,15,10,10),box(70,15,10,10),box(100,15,10,10)]);v.distribute(d,'x');close(d.getObjects()[1].getCenterPoint().x,60);
 assert.equal(v.preflight(d).vector,3);
 const text=new f.IText('GOMZI',{left:10,top:20,fontSize:24,fill:'#24371e'});
 const curve=new f.Path('M 20 50 Q 100 0 180 50',{left:20,top:30,stroke:'#233322',fill:null});
 const tscene=scene([curve,text]);const fitted=await v.textPath(tscene);
 assert.equal(fitted.type,'i-text');assert.equal(fitted.text,'GOMZI');assert.ok(fitted.path);assert.equal(tscene.getObjects().length,2);
 // Fabric 5 SVG serialization does not encode live textPath. Native JSON retains it.
 assert.ok(fitted.toObject().path);
 console.log('PASS: Fabric operation outputs, non-destructive region fill, clipping/release, distribution, extrusion, envelope, star, text-on-path JSON, preflight');
 if(process.env.GOMZI_VECTOR_OPS_PROOF){
  const can=createCanvas(850,530),raw=can.getContext('2d'),p=makeCtx(raw);
  p.fillStyle='#fcfaf3';p.fillRect(0,0,850,530);p.fillStyle='#20351b';p.font='bold 23px sans-serif';p.fillText('GOMZI • Native vector geometry test',22,28);
  const panels=[[c,'Weld / union',42,190],[q,'Contour',286,190],[b,'Polygon blend',500,190],[e,'Extrusion',42,390],[en,'Polygon envelope',286,390],[r,'7-point star',548,445]];
  for(const [s,label,x,y] of panels){for(const ob of s.getObjects()){ob.objectCaching=false;ob.render(p);}p.fillStyle='#233b20';p.font='17px sans-serif';p.fillText(label,x,y);}
  p.font='13px sans-serif';p.fillText('Actual Fabric path/polygon render · engine test, not browser UI',22,510);
  fs.writeFileSync(process.env.GOMZI_VECTOR_OPS_PROOF,can.toBuffer('image/png'));
 }
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
