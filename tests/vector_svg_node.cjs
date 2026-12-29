// Regression harness: real vendored Fabric parser, lxml-backed DOM adapter and native canvas.
// Requires @napi-rs/canvas and Python lxml. Not a browser UI test.
const assert=require('node:assert/strict'),path=require('node:path'),os=require('node:os');
process.chdir(path.resolve(__dirname,'..'));
const vm=require('vm'),fs=require('fs'),{spawnSync}=require('child_process'),{createCanvas,Image}=require('@napi-rs/canvas');
const XML='http://www.w3.org/2000/svg';
class E{
 constructor(tag,ns=XML){this.localName=tag.split(':').pop();this.tagName=tag;this.nodeName=tag;this.namespaceURI=ns;this.nodeType=1;this.attributes=[];this.childNodes=[];this.style={};}
 get children(){return this.childNodes.filter(n=>n.nodeType===1)}
 get firstChild(){return this.childNodes[0]}
 get firstElementChild(){return this.children[0]}
 get id(){return this.getAttribute('id')||''}
 get textContent(){return this.childNodes.map(n=>n.textContent).join('')}
 set textContent(t){this.childNodes=[new T(t)]}
 getAttribute(k){return this.attributes.find(a=>a.name===k)?.value??null}
 getAttributeNS(ns,k){return this.attributes.find(a=>a.namespaceURI===ns&&a.localName===k)?.value??null}
 hasAttribute(k){return this.getAttribute(k)!==null}
 setAttribute(k,v){this.setAttributeNS(null,k,v)}
 setAttributeNS(ns,k,v){let a=this.attributes.find(x=>x.name===k);if(a){a.value=String(v);return}this.attributes.push({name:k,nodeName:k,localName:k.split(':').pop(),namespaceURI:ns,value:String(v),nodeValue:String(v)})}
 removeAttribute(k){this.attributes=this.attributes.filter(a=>a.name!==k)}
 append(n){return this.appendChild(n)}
 appendChild(n){if(n.parentNode)n.parentNode.removeChild(n);n.parentNode=this;n.ownerDocument=this.ownerDocument;this.childNodes.push(n);return n}
 removeChild(n){this.childNodes=this.childNodes.filter(x=>x!==n);n.parentNode=null;return n}
 replaceChild(n,old){let i=this.childNodes.indexOf(old);this.childNodes[i]=n;n.parentNode=this;n.ownerDocument=this.ownerDocument;old.parentNode=null;return old}
 insertBefore(n,b){let i=this.childNodes.indexOf(b);if(i<0)return this.appendChild(n);n.parentNode=this;n.ownerDocument=this.ownerDocument;this.childNodes.splice(i,0,n);return n}
 cloneNode(deep){const e=new E(this.tagName,this.namespaceURI);e.attributes=this.attributes.map(a=>({...a}));e.ownerDocument=this.ownerDocument;if(deep)this.childNodes.forEach(n=>e.appendChild(n.cloneNode(true)));return e}
 getElementsByTagName(tag){return this.children.flatMap(c=>[...(tag==='*'||tag===c.tagName||tag===c.localName?[c]:[]),...c.getElementsByTagName(tag)])}
 getElementsByTagNameNS(ns,tag){return this.getElementsByTagName(tag).filter(c=>ns==='*'||c.namespaceURI===ns)}
 querySelectorAll(s){return this.getElementsByTagName('*').filter(e=>s==='[id]'?e.hasAttribute('id'):s.split(',').some(k=>e.localName===k.trim()))}
 querySelector(s){return this.querySelectorAll(s)[0]||null}
}
class T{constructor(t){this.nodeType=3;this.textContent=t;this.nodeValue=t;}cloneNode(){return new T(this.textContent)}}
class D {constructor(root){this.documentElement=root;this.nodeType=9;root.ownerDocument=this;this.defaultView={getComputedStyle(){return{}},devicePixelRatio:1};this.implementation={createDocument:(ns,tag)=>new D(new E(tag,ns)),createHTMLDocument:()=>this};}
 createElement(tag){if(tag==='canvas'){const c=createCanvas(1,1);c.style={};const get=c.getContext.bind(c);c.getContext=(...args)=>{const g=get(...args);return new Proxy(g,{get(t,k){const v=t[k];return typeof v==='function'?v.bind(t):v},set(t,k,v){t[k]=k==='textBaseline'&&v==='alphabetical'?'alphabetic':v;return true}})};return c}return new E(tag,null)}
 createElementNS(ns,t){const e=new E(t,ns);e.ownerDocument=this;return e}
 createTextNode(t){return new T(t)}
 querySelector(s){return this.documentElement.querySelector(s)}
 getElementsByTagName(t){return [ ...(t==='*'||t===this.documentElement.tagName?[this.documentElement]:[]),...this.documentElement.getElementsByTagName(t)] }
 getElementById(id){return this.getElementsByTagName('*').find(e=>e.id===id)||null}
}
const py=`import sys,json
from lxml import etree
root=etree.fromstring(sys.stdin.buffer.read(),etree.XMLParser(resolve_entities=False,no_network=True))
def n(e):
 q=etree.QName(e)
 attrs=[]
 for k,v in e.attrib.items():
  a=etree.QName(k)
  name=('xlink:'+a.localname) if a.namespace=='http://www.w3.org/1999/xlink' else a.localname
  attrs.append([a.namespace,name,v])
 c=[]
 if e.text:c.append(e.text)
 for x in e:
  if isinstance(x.tag,str):c.append(n(x))
  if x.tail:c.append(x.tail)
 return [q.namespace,q.localname,attrs,c]
print(json.dumps(n(root)))`;
function parse(s){const p=spawnSync('python',['-c',py],{input:s,encoding:'utf8',maxBuffer:20*1024*1024});if(p.status!==0)throw Error(p.stderr);const rec=(a)=>{if(typeof a==='string')return new T(a);const e=new E(a[1],a[0]);for(const at of a[2])e.setAttributeNS(...at);a[3].forEach(c=>e.appendChild(rec(c)));return e};const root=rec(JSON.parse(p.stdout)),d=new D(root);root.getElementsByTagName('*').forEach(n=>n.ownerDocument=d);return d;}
const esc=s=>String(s).replace(/&/g,'&amp;').replace(/"/g,'&quot;').replace(/</g,'&lt;');
class DP{parseFromString(s){return parse(s)}}
class XS{serializeToString(e){const rec=(n)=>n.nodeType===3?esc(n.textContent):'<'+n.tagName+(n.localName==='svg'?' xmlns="'+XML+'" xmlns:xlink="http://www.w3.org/1999/xlink"':'')+n.attributes.map(a=>' '+a.name+'="'+esc(a.value)+'"').join('')+'>'+n.childNodes.map(rec).join('')+'</'+n.tagName+'>';return rec(e.documentElement||e)}}
const doc=new D(new E('html'));doc.documentElement.style={};
const context={Document:D,HTMLDocument:D,Element:E,DOMParser:DP,XMLSerializer:XS,document:doc,window:{document:doc,devicePixelRatio:1,Image,setTimeout,clearTimeout,navigator:{userAgent:'node'},DOMParser:DP},console,Blob,setTimeout,clearTimeout};context.window.window=context.window;vm.createContext(context);vm.runInContext(fs.readFileSync('static/js/vendor/fabric-5.3.0.min.js','utf8'),context);vm.runInContext(fs.readFileSync('static/js/studio_vector.js','utf8'),context);
(async()=>{const s=context.window.GomziVectorStudio;const fixture='<svg xmlns="'+XML+'" width="200mm" height="80mm" viewBox="0 0 800 320"><defs><linearGradient id="g"><stop offset="0" stop-color="#888"/><stop offset="1" stop-color="#222"/></linearGradient></defs><rect width="800" height="320" fill="#fff"/><g id="artwork" transform="translate(100 30) rotate(15 50 50)"><path id="curve" d="M0 0 C30 -10 65 10 100 5 L100 60 L0 60 Z" fill="url(#g)"/></g><text x="100" y="100" font-family="Arial" font-size="20">GOMZI</text><line x1="0" y1="0" x2="50" y2="50" stroke="#000"/></svg>';

const out=await s.stageSvg(fixture,'fixture.svg');
assert.equal(out.width,756);assert.equal(out.height,302);assert.equal(out.objects.length,4);
assert.equal(out.objects[0].type,'rect');assert.equal(out.objects[1].type,'path');
assert.ok(Math.abs(out.objects[1].angle-15)<1e-6);assert.equal(out.objects[1].fill.type,'linear');
assert.equal(out.objects[2].type,'i-text');assert.equal(out.objects[2].text,'GOMZI');assert.equal(out.objects[3].type,'line');
assert.match(out.objects[1].toSVG(),/linearGradient/);
assert.throws(()=>s.prepareSvg('<svg xmlns="'+XML+'" width="100" height="100"><script>bad()</script></svg>'),/active/);
assert.throws(()=>s.prepareSvg('<svg xmlns="'+XML+'" width="100" height="100"><image href="https://example.com/a.png"/></svg>'),/External/);
console.log('PASS: SVG dimensions, 4 editable objects, rotation, gradient export, text, line, external content rejection');
const dir=fs.mkdtempSync(path.join(os.tmpdir(),'gomzi-vector-'));
try {
 const file=path.join(dir,'cap.svg');
 const result=spawnSync('inkscape',['cdr/Plant Protein Cap Chocolate.cdr','--export-type=svg','--export-filename='+file],{encoding:'utf8'});
 assert.equal(result.status,0,result.stderr||String(result.error));
 const cdr=await s.stageSvg(fs.readFileSync(file,'utf8'),'cap.cdr');
 assert.equal(cdr.objects.length,54);assert.ok(cdr.objects.every(o=>o.type==='path'));
 console.log('PASS: real CDR conversion -> 54 editable vector paths, '+cdr.width+' × '+cdr.height);
 if (process.env.GOMZI_VECTOR_PROOF_DIR) {
   const can=createCanvas(cdr.width,cdr.height),ctx=can.getContext('2d');
   ctx.fillStyle='white';ctx.fillRect(0,0,cdr.width,cdr.height);
   for(const o of cdr.objects){o.objectCaching=false;o.render(ctx);}
   fs.writeFileSync(path.join(process.env.GOMZI_VECTOR_PROOF_DIR,'cdr-fabric.png'),can.toBuffer('image/png'));
 }
} finally {fs.rmSync(dir,{recursive:true,force:true});}
})().catch(e=>{console.error(e.stack);process.exitCode=1});
