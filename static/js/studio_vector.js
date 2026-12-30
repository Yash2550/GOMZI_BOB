/* GOMZI vector workspace: deliberately separate from the pixel editor. */
(() => {
  'use strict';
  const SVG = 'http://www.w3.org/2000/svg';
  const XLINK = 'http://www.w3.org/1999/xlink';
  const MAX_BYTES = 12 * 1024 * 1024;
  const MAX_ELEMENTS = 6000;
  const allowed = new Set('svg g defs title desc metadata rect circle ellipse line polygon polyline path text tspan linearGradient radialGradient stop clipPath use symbol image style'.split(' '));
  const sourceOnly=new Set('mask pattern textPath filter feBlend feColorMatrix feComponentTransfer feComposite feConvolveMatrix feDiffuseLighting feDisplacementMap feDistantLight feDropShadow feFlood feFuncA feFuncB feFuncG feFuncR feGaussianBlur feMerge feMergeNode feMorphology feOffset fePointLight feSpecularLighting feSpotLight feTile feTurbulence marker'.split(' '));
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

  function prepareSvg(source,{sourceMode=false}={}) {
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
        if (!sourceMode&&(['filter','mask'].includes(key) || /(?:^|;)\s*(filter|mask)\s*:/i.test(value))) throw Error('SVG contains unsupported filter/mask effects; open a protected preview instead.');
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
        if (!allowed.has(tag)&&!(sourceMode&&sourceOnly.has(tag))) {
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
    // Display coordinates may be normalized, but physical dimensions and all
    // source vector geometry remain intact. Never stretch width/height separately.
    const scale=Math.min(Math.max(1,100/Math.min(w,h)),8192/Math.max(w,h),Math.sqrt(16000000/(w*h)));
    if(Math.min(w,h)*scale<100)throw Error('Extreme aspect ratio exceeds studio bounds.');
    if(scale<1)warnings.add('Large SVG workspace normalized; original physical page size retained.');
    const width=Math.round(w*scale),height=Math.round(h*scale);
    clean.documentElement.setAttribute('width',String(width));
    clean.documentElement.setAttribute('height',String(height));
    if (!validVB) clean.documentElement.setAttribute('viewBox','0 0 '+w+' '+h);
    if (root.querySelector('tspan')) warnings.add('Positioned SVG text runs checked against the original rendering.');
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
    const stack=String(obj.fontFamily||'sans-serif'), family=stack.split(',')[0].trim().replace(/^['"]|['"]$/g,'');
    if(/^(serif|sans-serif|monospace|system-ui|cursive|fantasy)$/i.test(family))return true;
    if(typeof FontFace==='undefined'||!document.fonts)return false;
    const weight=obj.fontWeight==='bold'?'700':String(obj.fontWeight==='normal'?400:obj.fontWeight||400);
    const style=obj.fontStyle==='italic'?'italic':'normal';
    const key=[family,weight,style].join('|');
    if(!fontChecks.has(key))fontChecks.set(key,(async()=>{
      const label={100:'Thin',200:'ExtraLight',300:'Light',400:'Regular',500:'Medium',600:'SemiBold',700:'Bold',800:'ExtraBold',900:'Black'}[weight]||'';
      const suffix=(weight==='400'?'':' '+label)+(style==='italic'?' Italic':'');
      const exactWeight=value=>{
        if(value==='normal')value='400';if(value==='bold')value='700';
        const limits=String(value).split(/\s+/).map(Number);
        return limits.length===1?limits[0]===Number(weight):limits[0]<=Number(weight)&&Number(weight)<=limits[1];
      };
      try{const faces=await document.fonts.load(style+' '+weight+' 16px '+JSON.stringify(family));if(faces.some(f=>exactWeight(f.weight)&&f.style===style))return true;}catch(_){}
      try{
        const names=[family+suffix];if(weight==='400'&&style==='normal')names.push(family+' Regular');
        if(!label)throw Error('Unknown local font weight.');
        const ff=new FontFace(family,names.map(n=>'local('+JSON.stringify(n)+')').join(', '),{weight,style});
        await ff.load();document.fonts.add(ff);return true;
      }catch(_){}
      try{
        const r=await fetch('/api/fonts/registry?q='+encodeURIComponent(family)+'&limit=40',{signal:AbortSignal.timeout(5000)});
        if(r.ok){
          const data=await r.json();
          const face=(data.fonts||[]).find(f=>f.family?.toLowerCase()===family.toLowerCase()&&Number(f.weight)===Number(weight)&&f.style===style&&f.is_embeddable&&f.face_id);
          if(face){
            const res=await fetch('/api/fonts/file/'+encodeURIComponent(face.face_id),{signal:AbortSignal.timeout(5000)});
            if(res.ok){const ff=new FontFace(family,await res.arrayBuffer(),{weight,style});await ff.load();document.fonts.add(ff);return true;}
          }
        }
      }catch(_){}
      return false;
    })());
    const ok=await fontChecks.get(key);
    if(ok){fabric.util.clearFabricFontCache(family);fabric.util.clearFabricFontCache(stack);obj.initDimensions();obj.setCoords();}else fontChecks.delete(key);
    return ok;
  }
  // Fabric does not implement the full SVG tspan layout engine. Adapt common
  // CorelDRAW/AI exports (independently positioned runs) without redrawing text.
  // Leave unsupported runs intact for the source-vs-editor fidelity gate.
  function prepareTextRuns(source){
    const doc=new DOMParser().parseFromString(source,'image/svg+xml');
    // Fabric inserts its own anonymous viewBox transform group. Only reify
    // source groups, not the parser-generated wrapper.
    for(const group of Array.from(doc.documentElement.querySelectorAll('g')))group.setAttribute('data-gomzi-source-group','1');
    for(const text of Array.from(doc.documentElement.querySelectorAll('text'))){
      const spans=Array.from(text.children);
      if(!spans.length||spans.some(n=>n.localName!=='tspan'||n.children.length||['dx','dy','rotate','transform','textLength'].some(k=>n.hasAttribute(k))))continue;
      if(Array.from(text.childNodes).some(n=>n.nodeType===3&&n.textContent.trim()))continue;
      const attrs=['x','y','fill','stroke','stroke-width','font-family','font-size','font-weight','font-style','text-anchor','dominant-baseline','alignment-baseline','letter-spacing','word-spacing','opacity','class','style'];
      if(spans.length===1){
        const span=spans[0];
        for(const k of attrs)if(span.hasAttribute(k)){
          const value=span.getAttribute(k);
          if(k==='class'||k==='style')text.setAttribute(k,[text.getAttribute(k),value].filter(Boolean).join(k==='style'?';':' '));
          else text.setAttribute(k,value);
        }
        text.textContent=span.textContent;continue;
      }
      if(spans.some(n=>!n.hasAttribute('x')||!n.hasAttribute('y')))continue;
      for(const [i,span] of spans.entries()){
        const run=text.cloneNode(false);
        run.setAttribute('id',span.getAttribute('id')||(text.getAttribute('id')||'text-run')+'-'+(i+1));
        for(const k of attrs)if(span.hasAttribute(k)){
          const value=span.getAttribute(k);
          if(k==='class'||k==='style')run.setAttribute(k,[run.getAttribute(k),value].filter(Boolean).join(k==='style'?';':' '));
          else run.setAttribute(k,value);
        }
        run.textContent=span.textContent;text.parentNode.insertBefore(run,text);
      }
      text.parentNode.removeChild(text);
    }
    return new XMLSerializer().serializeToString(doc);
  }
  function sourceUrl(svg){return 'data:image/svg+xml;charset=utf-8,'+encodeURIComponent(svg);}
  function sourceImage(svg){
    return new Promise((resolve,reject)=>{
      const image=new Image(),timer=setTimeout(()=>reject(Error('Original SVG could not render in time.')),15000);
      image.onload=()=>{clearTimeout(timer);resolve(image);};
      image.onerror=()=>{clearTimeout(timer);reject(Error('Original SVG render failed.'));};
      image.src=sourceUrl(svg);
    });
  }
  // Render actual SVG browser reference and actual Fabric scene at the same
  // zoom. This is a sampled appearance check, not proof of exact font parity.
  async function compareAppearance(page){
    const image=page.referenceImage||await sourceImage(page.svg),scale=Math.min(1,1200/Math.max(page.width,page.height));
    const w=Math.max(1,Math.round(page.width*scale)),h=Math.max(1,Math.round(page.height*scale));
    const canvas=()=>{const c=document.createElement('canvas');c.width=w;c.height=h;return c;};
    const a=canvas(),b=canvas(),ac=a.getContext('2d',{willReadFrequently:true}),bc=b.getContext('2d',{willReadFrequently:true});
    ac.fillStyle='#fff';ac.fillRect(0,0,w,h);ac.drawImage(image,0,0,w,h);
    bc.fillStyle=page.background||'#fff';bc.fillRect(0,0,w,h);bc.save();bc.scale(w/page.width,h/page.height);
    for(const o of page.objects){const prev=o.objectCaching;o.objectCaching=false;try{o.render(bc);}finally{o.objectCaching=prev;}}
    bc.restore();
    const p=ac.getImageData(0,0,w,h).data,q=bc.getImageData(0,0,w,h).data;
    let total=0,bad=0,tiles=new Map();
    for(let i=0;i<p.length;i+=4){
      const d=(Math.abs(p[i]-q[i])+Math.abs(p[i+1]-q[i+1])+Math.abs(p[i+2]-q[i+2]))/3;
      total+=d;if(d>36)bad++;
      const px=i/4,k=Math.floor((px%w)/40)+','+Math.floor(Math.floor(px/w)/40);
      const tile=tiles.get(k)||[0,0];tile[0]+=d>48?1:0;tile[1]++;tiles.set(k,tile);
    }
    const count=w*h,mean=total/count/255,different=bad/count,local=Math.max(...Array.from(tiles.values(),t=>t[0]/t[1]));
    return {passed:mean<=.016&&different<=.035&&local<=.32,mean,different,local,
      originalPreview:a.toDataURL('image/png'),editablePreview:b.toDataURL('image/png')};
  }
  async function protectedSource(page){
    const image=await sourceImage(page.svg);
    const obj=new fabric.Image(image,{left:0,top:0,originX:'left',originY:'top',scaleX:page.width/image.naturalWidth,scaleY:page.height/image.naturalHeight,
      assetType:'protected_svg',name:'Original SVG — protected artwork',layerCategory:'Original source',
      isLockedArtwork:true,locked:true,selectable:false,evented:false,lockMovementX:true,lockMovementY:true});
    return {...page,objects:[obj],warnings:[...page.warnings,'Original SVG appearance retained as one protected image object; Use SVG source to edit individual source elements without flattening the original.']};
  }
  function sourceElementList(svg){
    const doc=new DOMParser().parseFromString(svg,'image/svg+xml');
    const elements=Array.from(doc.documentElement.querySelectorAll('text,tspan,textPath,rect,circle,ellipse,line,polygon,polyline,path,image,g,use,linearGradient,radialGradient,stop,mask,clipPath,pattern,filter'));
    return {doc,elements};
  }
  function sourceProperties(el){
    if(!el)return [];
    const common=['transform','opacity','fill-opacity','stroke-opacity','stroke-width','display'];
    const byTag={rect:['x','y','width','height','rx','ry'],circle:['cx','cy','r'],ellipse:['cx','cy','rx','ry'],line:['x1','y1','x2','y2'],polygon:['points'],polyline:['points'],path:['d'],image:['x','y','width','height'],use:['x','y','width','height'],text:['x','y','dx','dy','font-size','font-family','font-weight','letter-spacing','text-anchor'],tspan:['x','y','dx','dy','font-size','font-family','font-weight','letter-spacing'],textPath:['startOffset','font-size','font-family'],linearGradient:['x1','y1','x2','y2','gradientTransform'],radialGradient:['cx','cy','r','fx','fy','gradientTransform'],stop:['offset','stop-color','stop-opacity'],mask:['x','y','width','height'],pattern:['x','y','width','height','patternTransform'],filter:['x','y','width','height']};
    return [...new Set([...(byTag[el.localName]||[]),...common])];
  }
  function updateSourceProperty(el,key,raw){
    if(!sourceProperties(el).includes(key))throw Error('Property is not supported for this element.');
    const v=String(raw).trim();
    if(v.length>100000||/[<>\\]|javascript:|url\(|data:/i.test(v))throw Error('Unsupported SVG property value.');
    const css=['opacity','fill-opacity','stroke-opacity','stroke-width','display','font-size','font-family','font-weight','letter-spacing','text-anchor','stop-color','stop-opacity'];
    if(!v){el.removeAttribute(key);if(css.includes(key))el.style?.removeProperty(key);return;}
    if(['opacity','fill-opacity','stroke-opacity','stop-opacity'].includes(key)&&!(Number.isFinite(Number(v))&&Number(v)>=0&&Number(v)<=1))throw Error('Opacity must be between 0 and 1.');
    if(key==='d'&&!/^[MmLlHhVvCcSsQqTtAaZz0-9eE+.,\s-]+$/.test(v))throw Error('Invalid SVG path data.');
    if(key==='points'&&!/^[0-9eE+.,\s-]+$/.test(v))throw Error('Invalid SVG point list.');
    if(['transform','gradientTransform','patternTransform'].includes(key)&&!/^(?:(?:matrix|translate|scale|rotate|skewX|skewY)\([0-9eE+.,\s-]+\)\s*)+$/.test(v))throw Error('Invalid SVG transform.');
    if(key==='display'&&!['none','inline','inherit'].includes(v))throw Error('Use inline, none, or inherit.');
    if(!['d','points','transform','gradientTransform','patternTransform','display','font-family','font-weight','text-anchor','stop-color'].includes(key)&&!/^[-+0-9.eE,\s]+(?:px|pt|mm|cm|in|em|%)?$/.test(v))throw Error('Enter a numeric SVG value.');
    if(key==='stop-color'&&!/^(?:#[0-9a-f]{3,8}|[a-z]+|rgba?\([0-9.,%\s]+\))$/i.test(v))throw Error('Invalid stop color.');
    el.setAttribute(key,v);if(css.includes(key))el.style?.setProperty(key,v,'important');
  }
  function updateSourceElement(svg,index,attrs){
    const {doc,elements}=sourceElementList(svg),el=elements[index];
    if(!el)throw Error('Source element no longer exists.');
    if(attrs.text!==undefined){
      if(!['text','tspan','textPath'].includes(el.localName)||el.children.length)throw Error('Select a leaf text run.');
      el.textContent=String(attrs.text);
    }
    // Explicit paint override, preserve every unrelated source attribute.
    for(const key of ['fill','stroke'])if(attrs[key]!==undefined){
      const value=String(attrs[key]).trim();
      if(!/^(?:#[0-9a-f]{3,8}|none|currentColor|[a-z]+|rgba?\([0-9.,%\s]+\)|url\(#[\w:.%-]+\))$/i.test(value))throw Error('Enter a safe SVG color or local paint reference.');
      el.setAttribute(key,value);if(el.style)el.style.setProperty(key,value,'important');
    }
    if(attrs.property)updateSourceProperty(el,attrs.property.key,attrs.property.value);
    return new XMLSerializer().serializeToString(doc);
  }
  function stageSvg(source, filename, {preserveGroups=false}={}) {
    const page=prepareSvg(source),trails=new WeakMap();
    return new Promise((resolve,reject) => {
      const timer=setTimeout(()=>reject(Error('SVG parsing timed out; current artwork unchanged.')),20000);
      try {
        fabric.loadSVGFromString(prepareTextRuns(page.svg),async(objects,options)=>{
          clearTimeout(timer);
          try {
            if (!objects?.length || objects.some(o=>!o)) throw Error('No complete editable SVG artwork could be loaded.');
            const groupEntries=[];
            const result=objects.map(o=>{
              const trail=trails.get(o)||[];
              const meta={name:o.name||o.type,layerCategory:o.layerCategory||'Vector Artwork',assetType:o.type==='image'?'retained_raster':'native_vector'};
              if (o.type==='text') {
                const props=o.toObject();delete props.type;delete props.text;
                o=new fabric.IText(o.text,{...props,fill:o.fill,stroke:o.stroke,clipPath:o.clipPath,shadow:o.shadow});
              }
              if (['i-text','text','textbox'].includes(o.type)) { meta.assetType='editable_text';meta.isNativeVectorText=true;meta.isImportedText=true; }
              o.set(meta);o.setCoords();groupEntries.push({o,trail});return o;
            });
            const textObjects=result.filter(o=>o.assetType==='editable_text');
            const states=await Promise.all(textObjects.map(resolveFont));
            const unresolved=[...new Set(textObjects.filter((o,i)=>!states[i]).map(o=>o.fontFamily))];
            if(unresolved.length)page.warnings.push('Font review: '+unresolved.join(', ')+'. Original font names retained.');
            function groupLevel(entries,depth){
              const output=[];
              for(let i=0;i<entries.length;){
                const entry=entries[i],node=entry.trail[depth];
                if(!node){output.push(entry.o);i++;continue;}
                let end=i+1;while(end<entries.length&&entries[end].trail[depth]===node)end++;
                const children=groupLevel(entries.slice(i,end),depth+1);
                const name=node.getAttribute('id')||'SVG group';
                output.push(new fabric.Group(children,{name,layerCategory:entry.o.layerCategory,assetType:'native_vector_group',subTargetCheck:true}));
                i=end;
              }
              return output;
            }
            const scene=preserveGroups?groupLevel(groupEntries,0):result;
            resolve({...page,objects:scene,filename,options,unresolvedFonts:unresolved});
          } catch(err){reject(err);}
        },(el,obj)=>{
          if(!obj)return;
          const names=[],trail=[];for(let p=el.parentNode;p&&p.localName!=='svg';p=p.parentNode){if(p.localName==='g'&&p.getAttribute('data-gomzi-source-group')==='1'){trail.unshift(p);if(p.getAttribute('id'))names.unshift(p.getAttribute('id'));}}
          trails.set(obj,trail);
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

  window.GomziVectorStudio={prepareSvg,stageSvg,nodeControls,compareAppearance,protectedSource,prepareTextRuns,sourceElementList,updateSourceElement,sourceProperties};
})();
