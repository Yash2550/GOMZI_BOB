const {readFileSync}=require('node:fs');
const {strict:assert}=require('node:assert');
const vm=require('node:vm');
// Execute the actual worker algorithm without DOM/browser dependencies.
const html=readFileSync('static/photo_editor.html','utf8');
const code=html.slice(html.indexOf('function inpaintCore('),html.indexOf('/* Object selection: GrabCut.'));
const context=vm.createContext({Uint8Array,Uint8ClampedArray,Float32Array,Int32Array,Math});
vm.runInContext(code+';this.fill=inpaintCore;',context);
const w=96,h=64,n=w*h,src=new Uint8ClampedArray(n*4),mask=new Uint8Array(n);
for(let y=0;y<h;y++)for(let x=0;x<w;x++){
  const i=y*w+x,k=i*4,v=45+(x%3);
  src.set([v,v+1,v+2,255],k);
  if(x>=30&&x<44&&y>=20&&y<30){mask[i]=255;src.set([245,245,245,255],k)}
  if(x>=73&&x<77&&y>=8&&y<54)src.set([255,255,255,255],k);
}
// Transparent pixels outside the selected region must not change.
src.set([0,0,0,0],0);
const saved=src.slice(),out=context.fill(src,mask,w,h,{avoid:true,adapt:true,seed:0},()=>{});
assert.deepEqual(src,saved,'source must be immutable');
assert.equal(out.length,src.length);
for(let i=0;i<n;i++){
  const k=i*4;
  if(!mask[i])assert.deepEqual(out.slice(k,k+4),src.slice(k,k+4),'unselected pixel '+i);
  else assert.ok(out[k]<80 && out[k+1]<80 && out[k+2]<80,'clean texture restoration '+i);
}
assert.throws(()=>context.fill(src,new Uint8Array(n),w,h,{avoid:true},()=>{}),/non-empty/);
const all=new Uint8Array(n).fill(255);
assert.throws(()=>context.fill(src,all,w,h,{avoid:true},()=>{}),/clean background|donor/);
const checker=new Uint8ClampedArray(n*4);
for(let i=0;i<n;i++){const v=(i%w+Math.floor(i/w))%2?255:0;checker.set([v,v,v,255],i*4)}
assert.throws(()=>context.fill(checker,mask,w,h,{avoid:true},()=>{}),/clean background|donor/);
console.log('Native fill: restoration, source immutability, exact out-of-mask pixels, invalid mask and no-donor rejection passed.');
