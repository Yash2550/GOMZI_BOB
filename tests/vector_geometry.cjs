// Geometry regression using the repository's actual Fabric build. A minimal
// document shim is needed only to initialise Fabric; no browser UI is mocked.
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const path = require('node:path');
const root = path.resolve(__dirname,'..');
const doc = {
  documentElement: {style:{}},
  createElement(tag) {
    return {style:{}, setAttribute(){},appendChild(){},getElementsByTagName(){return []},
      getContext(){return {}}};
  },
  createElementNS(ns,tag){return this.createElement(tag)},
  getElementsByTagName(){return []},
  defaultView:{getComputedStyle(){return{}},devicePixelRatio:1}
};
doc.implementation={createHTMLDocument(){return doc}};
const context={document:doc,window:{document:doc,devicePixelRatio:1,setTimeout,clearTimeout,navigator:{userAgent:'node'}},
  Document:function(){},HTMLDocument:function(){},Element:function(){},console,setTimeout,clearTimeout};
context.window.window=context.window;
vm.createContext(context);
vm.runInContext(fs.readFileSync(path.join(root,'static/js/vendor/fabric-5.3.0.min.js'),'utf8'),context);
vm.runInContext(fs.readFileSync(path.join(root,'static/js/studio_vector.js'),'utf8'),context);
const f=context.fabric, studio=context.window.GomziVectorStudio;
function world(o,p){return f.util.transformPoint(new f.Point(p.x-o.pathOffset.x,p.y-o.pathOffset.y),o.calcTransformMatrix());}
function close(a,b){assert.ok(Math.hypot(a.x-b.x,a.y-b.y)<1e-5,JSON.stringify({a,b}));}
for(const angle of [0,37,-83]){
  const polygon=new f.Polygon([{x:0,y:0},{x:80,y:20},{x:40,y:70}],{left:100,top:130,angle,scaleX:1.4,scaleY:.8,strokeWidth:2});
  const before=world(polygon,polygon.points[0]),other=world(polygon,polygon.points[1]);
  const controls=studio.nodeControls(polygon);
  const goal={x:before.x+22,y:before.y-14};
  assert.equal(controls.node0.actionHandler({}, {target:polygon},goal.x,goal.y),true);
  close(world(polygon,polygon.points[0]),goal);
  close(world(polygon,polygon.points[1]),other);
  const curve=new f.Path('M 10 10 C 50 30 80 20 100 40 L 90 100 Z',{left:110,top:55,angle,scaleX:.7,scaleY:1.6,strokeWidth:2});
  const get=(i,j)=>({x:curve.path[i][j],y:curve.path[i][j+1]});
  const current=world(curve,get(1,1)),stable=world(curve,get(1,5));
  const target={x:current.x-17,y:current.y+29};
  assert.equal(studio.nodeControls(curve).node1.actionHandler({}, {target:curve},target.x,target.y),true);
  close(world(curve,get(1,1)),target);close(world(curve,get(1,5)),stable);
  assert.ok(curve.toSVG().includes(' C '));
  console.log('PASS: polygon and cubic controls preserve unchanged world coordinates at angle',angle);
}
assert.throws(()=>studio.nodeControls(new f.Rect({width:20,height:20})),/Select a path/);
console.log('PASS: unsupported shape rejected');
