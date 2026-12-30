/* GOMZI vector workspace: deliberately separate from the pixel editor. */
(() => {
  'use strict';
  const SVG = 'http://www.w3.org/2000/svg';
  const XLINK = 'http://www.w3.org/1999/xlink';
  const MAX_BYTES = 12 * 1024 * 1024;
  const MAX_ELEMENTS = 6000;
  const allowed = new Set('svg g defs title desc metadata rect circle ellipse line polygon polyline path text tspan linearGradient radialGradient stop clipPath use symbol image style'.split(' '));
  const paintUrl = /url\(\s*['"]?([^)'"]+)['"]?\s*\)/gi;
  const validRef = value => !value.split('/').some(x=>x==='..'||x==='.') && ( /^#[\w:.%-]+$/.test(value) || /^\/static\/cdr_assets\/[a-zA-Z0-9_-]+(?:\/[a-zA-Z0-9_.-]+)*$/.test(value) ||
    /^data:image\/(?:png|jpeg|webp|gif|bmp);base64,[a-z0-9+/=\s]+$/i.test(value));
  const safeCss = value => !/@|\\|expression\s*\(|javascript:|data:|https?:/i.test(value) &&
    [...value.matchAll(paintUrl)].every(m => /^#[\w:.%-]+$/.test(m[1].trim()));
  const lengthPx = (value, fallback) => {
    if (!value) return fallback;
    const m = /^\s*([+]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?)\s*(px|mm|cm|in|pt|pc)?\s*$/i.exec(value);
    if (!m) return fallback;
    return +m[1] * ({mm:96/25.4,cm:96/2.54,in:96,pt:96/72,pc:16,px:1}[m[2]?.toLowerCase()||'px']);
  };

  function prepareSvg(source) {
    if (typeof source !== 'string' || !source.trim() || new Blob([source]).size > MAX_BYTES) throw Error('Choose an SVG up to 12 MiB.');
    if (/<!\s*(?:DOCTYPE|ENTITY)/i.test(source)) throw Error('SVG external entities and doctypes are not supported.');
    const parsed = new DOMParser().parseFromString(source, 'image/svg+xml');
    const root = parsed.documentElement;
    if (root.localName !== 'svg' || parsed.querySelector('parsererror')) throw Error('Invalid SVG document.');
    if (root.querySelectorAll('*').length > MAX_ELEMENTS) throw Error('SVG exceeds the editable object limit.');
    const warnings = new Set();
    const clean = document.implementation.createDocument(SVG, 'svg', null);
    function copy(node, dest) {
      for (const attr of node.attributes) {
        const key = attr.localName, value = attr.value.trim();
        if (attr.namespaceURI === 'http://www.w3.org/2000/xmlns/' || key.startsWith('xmlns')) continue;
        if (/^on/i.test(key) || /(?:javascript|vbscript):/i.test(value)) { warnings.add('Script attributes removed'); continue; }
        if (key === 'href' || key === 'src') {
          if (!validRef(value) || (node.localName !== 'image' && !value.startsWith('#'))) throw Error('External or unsupported SVG resource; embed images first.');
          dest.setAttributeNS(XLINK, 'xlink:href', value);
          continue;
        }
        if (key === 'style' || /url\(/i.test(value)) {
          if (!safeCss(value)) throw Error('SVG has external or unsupported CSS resources.');
        }
        if (['filter','mask'].includes(key) || /(?:^|;)\s*(filter|mask)\s*:/i.test(value)) throw Error('SVG contains unsupported filter/mask effects; open a protected preview instead.');
        if (attr.namespaceURI && attr.namespaceURI !== 'http://www.w3.org/XML/1998/namespace') continue; // application metadata
        if (attr.namespaceURI) dest.setAttributeNS(attr.namespaceURI, attr.name, value);
        else dest.setAttribute(key,value);
      }
      for (const child of node.childNodes) {
        if (child.nodeType === 3 || child.nodeType === 4) {
          if (node.localName === 'style' && !safeCss(child.textContent)) throw Error('SVG contains unsupported CSS.');
          dest.append(clean.createTextNode(child.textContent)); continue;
        }
        if (child.nodeType !== 1) continue;
        const tag = child.localName;
        if (['script','foreignObject','iframe','object','embed','animate','animateTransform','set'].includes(tag)) throw Error('SVG contains active or unsupported content.');
        if (!allowed.has(tag)) {
          // Metadata can be ignored; unknown painted features cannot.
          if (child.namespaceURI !== SVG && child.namespaceURI !== null) { warnings.add('Application-specific metadata omitted'); continue; }
          throw Error('Unsupported SVG element: '+tag+'. Use a compatible export or protected preview.');
        }
        if (tag === 'metadata' || tag === 'title' || tag === 'desc') continue;
        const out = clean.createElementNS(SVG,tag);
        dest.append(out);copy(child,out);
      }
    }
    copy(root,clean.documentElement);
    const vb = (root.getAttribute('viewBox')||'').trim().split(/[\s,]+/).map(Number);
    const validVB = vb.length===4 && vb.every(Number.isFinite) && vb[2]>0 && vb[3]>0;
    let w=lengthPx(root.getAttribute('width'),validVB?vb[2]:null), h=lengthPx(root.getAttribute('height'),validVB?vb[3]:null);
    if (!(Number.isFinite(w)&&Number.isFinite(h)&&w>0&&h>0) || w>100000 || h>100000) throw Error('SVG needs valid page dimensions or viewBox.');
    const scale=Math.max(1,100/Math.min(w,h));
    if (Math.max(w,h)*scale>8192 || w*h*scale*scale>16000000) throw Error('SVG page exceeds studio bounds.');
    const width=Math.round(w*scale),height=Math.round(h*scale);
    clean.documentElement.setAttribute('width',String(width));
    clean.documentElement.setAttribute('height',String(height));
    if (!validVB) clean.documentElement.setAttribute('viewBox','0 0 '+w+' '+h);
    if (root.querySelector('tspan')) warnings.add('Complex positioned text spans may not retain their original layout.');
    if (root.querySelector('use')) {
      const ids=new Map();
      for(const node of clean.documentElement.querySelectorAll('[id]')){
        if(ids.has(node.id))throw Error('Duplicate SVG identifier.');
        ids.set(node.id,node);
      }
      let expanded=0;
      function inspect(node,trail) {
        if(++expanded>MAX_ELEMENTS)throw Error('SVG symbol expansion exceeds object limit.');
        if(node.localName==='use'){
          const href=node.getAttributeNS(XLINK,'href')||node.getAttribute('href')||'';
          const key=href.slice(1), target=ids.get(key);
          if(!target||trail.has(key))throw Error('Missing or cyclic SVG symbol.');
          inspect(target,new Set([...trail,key]));
        } else for(const child of node.children)inspect(child,trail);
      }
      inspect(clean.documentElement,new Set());
      warnings.add('Symbol instances are expanded for independent editing.');
    }
    return {svg:new XMLSerializer().serializeToString(clean),width,height,dimensions:{width:w*25.4/96,height:h*25.4/96},warnings:[...warnings]};
  }

  const fontChecks=new Map();
  async function resolveFont(obj) {
    const family=String(obj.fontFamily||'sans-serif').replace(/^['"]|['"]$/g,'');
    if(/^(serif|sans-serif|monospace|system-ui|cursive|fantasy)$/i.test(family))return true;
    if(typeof FontFace==='undefined'||!document.fonts)return false;
    const weight=obj.fontWeight==='bold'?'700':String(obj.fontWeight==='normal'?400:obj.fontWeight||400);
    const style=obj.fontStyle==='italic'?'italic':'normal';
    const key=[family,weight,style].join('|');
    if(!fontChecks.has(key))fontChecks.set(key,(async()=>{
      const suffix=(Number(weight)>=600?' Bold':'')+(style==='italic'?' Italic':'');
      try{
        const ff=new FontFace(family,'local('+JSON.stringify(family+suffix)+')',{weight,style});
        await ff.load();document.fonts.add(ff);return true;
      }catch(_){}
      try{
        const r=await fetch('/api/fonts/registry?q='+encodeURIComponent(family)+'&limit=40',{signal:AbortSignal.timeout(5000)});
        if(r.ok){
          const data=await r.json();
          const face=(data.fonts||[]).find(f=>f.family?.toLowerCase()===family.toLowerCase()&&(Number(f.weight)>=600)===(Number(weight)>=600)&&f.style===style&&f.is_embeddable&&f.face_id);
          if(face){
            const res=await fetch('/api/fonts/file/'+encodeURIComponent(face.face_id),{signal:AbortSignal.timeout(5000)});
            if(res.ok){const ff=new FontFace(family,await res.arrayBuffer(),{weight,style});await ff.load();document.fonts.add(ff);return true;}
          }
        }
      }catch(_){}
      return false;
    })());
    const ok=await fontChecks.get(key);
    if(ok){fabric.util.clearFabricFontCache(family);obj.initDimensions();obj.setCoords();}
    return ok;
  }
  function stageSvg(source, filename) {
    const page=prepareSvg(source);
    return new Promise((resolve,reject) => {
      const timer=setTimeout(()=>reject(Error('SVG parsing timed out; current artwork unchanged.')),20000);
      try {
        fabric.loadSVGFromString(page.svg,async(objects,options)=>{
          clearTimeout(timer);
          try {
            if (!objects?.length || objects.some(o=>!o)) throw Error('No complete editable SVG artwork could be loaded.');
            const result=objects.map(o=>{
              const meta={name:o.name||o.type,layerCategory:o.layerCategory||'Vector Artwork',assetType:o.type==='image'?'retained_raster':'native_vector'};
              if (o.type==='text') {
                const props=o.toObject();delete props.type;delete props.text;
                o=new fabric.IText(o.text,{...props,fill:o.fill,stroke:o.stroke,clipPath:o.clipPath,shadow:o.shadow});
              }
              if (['i-text','text','textbox'].includes(o.type)) { meta.assetType='editable_text';meta.isNativeVectorText=true;meta.isImportedText=true; }
              o.set(meta);o.setCoords();return o;
            });
            const textObjects=result.filter(o=>o.assetType==='editable_text');
            const states=await Promise.all(textObjects.map(resolveFont));
            const unresolved=[...new Set(textObjects.filter((o,i)=>!states[i]).map(o=>o.fontFamily))];
            if(unresolved.length)page.warnings.push('Font review: '+unresolved.join(', ')+'. Original font names retained.');
            resolve({...page,objects:result,filename,options});
          } catch(err){reject(err);}
        },(el,obj)=>{
          if(!obj)return;
          const names=[];for(let p=el.parentNode;p&&p.localName!=='svg';p=p.parentNode){if(p.localName==='g'&&p.getAttribute('id'))names.unshift(p.getAttribute('id'));}
          obj.name=el.getAttribute('id')||el.localName;
          obj.layerCategory=names.join(' / ')||'Vector Artwork';
        });
      }catch(e){clearTimeout(timer);reject(e);}
    });
  }

  // Node controls establish an absolute source-coordinate anchor before recalculating
  // bounds, so other nodes do not jump as a path/polygon gets larger or smaller.
  function nodeControls(obj) {
    const isPath=obj.type==='path';
    if (!isPath && !['polygon','polyline'].includes(obj.type)) throw Error('Select a path, polygon or polyline to edit nodes.');
    const refs=[];
    if (isPath) {
      obj.path.forEach((cmd,i)=>{if (['M','L','Q','C'].includes(cmd[0])) for(let j=1;j+1<cmd.length;j+=2)refs.push({i,j});});
    } else obj.points.forEach((p,i)=>refs.push({i,j:0}));
    if (!refs.length || refs.length>250) throw Error('Node editing supports 1–250 control points per shape.');
    const point=(r)=>isPath?{x:obj.path[r.i][r.j],y:obj.path[r.i][r.j+1]}:obj.points[r.i];
    const controls={};
    refs.forEach((r,index)=>{
      controls['node'+index]=new fabric.Control({
        actionName:'modifyPath',cursorStyle:'crosshair',cornerSize:9,
        positionHandler(_d,_m,target){
          const p=point(r);
          return fabric.util.transformPoint(new fabric.Point(p.x-target.pathOffset.x,p.y-target.pathOffset.y),
            fabric.util.multiplyTransformMatrices(target.canvas.viewportTransform,target.calcTransformMatrix()));
        },
        actionHandler(_e,transform,x,y){
          const t=transform.target;
          const oldOffset=new fabric.Point(t.pathOffset.x,t.pathOffset.y);
          const matrix=t.calcTransformMatrix();
          const local=fabric.util.transformPoint(new fabric.Point(x,y),fabric.util.invertTransform(matrix));
          const source={x:local.x+oldOffset.x,y:local.y+oldOffset.y};
          if(isPath){t.path[r.i][r.j]=source.x;t.path[r.i][r.j+1]=source.y;t._setPath(t.path);}
          else{t.points[r.i]=source;t._setPositionDimensions({});}
          const delta=new fabric.Point(t.pathOffset.x-oldOffset.x,t.pathOffset.y-oldOffset.y);
          const center=fabric.util.transformPoint(delta,matrix);
          t.setPositionByOrigin(center,'center','center');
          t.set('dirty',true);t.setCoords();return true;
        }
      });
    });
    return controls;
  }

  window.GomziVectorStudio={prepareSvg,stageSvg,nodeControls};
})();
