// Full production template in real Chromium. Network APIs are intentionally
// stubbed; no credentials, production DB or paid provider calls are involved.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {execFileSync}=require('node:child_process'),{chromium}=require('playwright');
const root=path.resolve(__dirname,'..');
const html=execFileSync(process.env.PYTHON_EXECUTABLE||'python3',['-c',`from jinja2 import Environment, FileSystemLoader
print(Environment(loader=FileSystemLoader('templates')).get_template('index.html').render(current_user=dict(full_name='GOMZI',role='ADMIN'),workspace_mode='admin',csrf_token=lambda:'test'))`],{cwd:root,maxBuffer:4*1024*1024,encoding:'utf8'});
(async()=>{
 let browser;
 try{
  browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,headless:true,args:['--no-sandbox']});
  const p=await browser.newPage({viewport:{width:1920,height:1080}}),errors=[];
  p.on('pageerror',e=>errors.push(e.message));
  let skipPdfVectors=false;
  p.on('dialog',d=>d.type()==='prompt'?d.accept('EDITED PDF TEXT'):skipPdfVectors&&d.message().startsWith('Also check editable PDF graphic vectors?')?d.dismiss():d.accept());
  const tile=require('@napi-rs/canvas').createCanvas(180,60),ctx=tile.getContext('2d');
  ctx.fillStyle='#e9f0d4';ctx.fillRect(0,0,180,60);ctx.fillStyle='#32451c';ctx.fillRect(10,10,160,40);
  const png=tile.toDataURL('image/png');let traceCalls=0,reconstructionCalls=0,pdfVectorMode="";
  await p.route('**/*',async route=>{
   const u=new URL(route.request().url());
   if(u.origin!=='http://localhost')return route.abort();
   if(u.pathname==='/design-studio'||u.pathname==='/')return route.fulfill({body:html,contentType:'text/html'});
   if(u.pathname.startsWith('/static/')){
    const f=path.resolve(root,'.'+u.pathname);
    if(f.startsWith(root+path.sep)&&fs.existsSync(f)&&fs.statSync(f).isFile())return route.fulfill({path:f});
   }
   if(u.pathname==='/api/photo-studio/render-document'){
    if(skipPdfVectors)assert.match(route.request().postData(),/name="vectors"\r\n\r\n0/);
    const bg=require('@napi-rs/canvas').createCanvas(600,200),bc=bg.getContext('2d');bc.fillStyle='#f3e6ce';bc.fillRect(0,0,600,200);
    const ink=require('@napi-rs/canvas').createCanvas(50,18),ic=ink.getContext('2d');ic.fillStyle='#663311';ic.fillRect(0,0,50,18);
    return route.fulfill({json:{vector_svg:pdfVectorMode?'<svg xmlns="http://www.w3.org/2000/svg" width="600" height="200"><rect width="600" height="200" fill="'+(pdfVectorMode==="match"?"#f3e6ce":"#ff0000")+'"/></svg>':undefined,width:600,height:200,dpi:300,width_mm:50.8,height_mm:16.933333,layers:[{x:20,y:30,png:ink.toDataURL('image/png'),text:{str:'Original PDF text',x:20,y:30,size:18,font:'Arial',color:'#663311'}}],background:bg.toDataURL('image/png')}});
   }
   if(u.pathname.includes('/api/canva/import-design')){reconstructionCalls++;return route.fulfill({status:500,json:{error:'SVG should never enter reconstruction'}});}
   if(u.pathname==='/api/ai/generate')return route.fulfill({json:{success:true,image_url:png,provider:'fixture',model:'deterministic test'}});
   if(u.pathname==='/api/canva/convert-to-vector'){
    traceCalls++;assert.match(route.request().postDataJSON().image_data,/^data:image\/png;base64,/);
    return route.fulfill({json:{success:true,fabric_json:{width:180,height:60,objects:[
     {type:'rect',left:0,top:0,width:180,height:60,fill:'#e9f0d4'},
     {type:'rect',left:10,top:10,width:160,height:40,fill:'#32451c'},
     {type:'textbox',left:20,top:17,width:142,text:'GOMZI VECTOR',fontFamily:'Arial',fontSize:16,fill:'#fff'}]}}});
   }
   if(u.pathname==='/api/ai/providers')return route.fulfill({json:{success:true,providers:[]}});
   if(u.pathname==='/api/photoshop/status')return route.fulfill({json:{available:false}});
   return route.fulfill({status:404,json:{}});
  });
  await p.goto('http://localhost/design-studio');
  await p.waitForFunction(()=>document.querySelector('#proEngineModeTag')?.textContent==='Design Studio V7 · Ready');
  assert.equal(await p.locator('#viewDesignStudio').isVisible(),true);
  assert.equal(await p.locator('#studioLeftPanel').evaluate(el=>el.classList.contains('collapsed')),true);
  assert.equal(await p.locator('#canvaLiveJarPanel').isVisible(),false);
  assert.equal(await p.locator('#vectorObjectsDock').isVisible(),true);
  await p.waitForFunction(()=>canvaCanvas.getObjects().length>0);
  assert.equal(await p.locator('body').getAttribute('data-studio-theme'),'dark');
  // Actual pointer + keyboard edits, not a synthetic modification of text.
  const getTitle=()=>p.evaluate(()=>{
    const o=canvaCanvas.getObjects().find(x=>x.name==='Main Product Title');
    const point=fabric.util.transformPoint(o.getCenterPoint(),canvaCanvas.viewportTransform),r=canvaCanvas.upperCanvasEl.getBoundingClientRect();
    return {x:r.left+point.x,y:r.top+point.y,text:o.text,weight:o.fontWeight,family:o.fontFamily,size:o.fontSize,left:o.left,top:o.top,count:canvaCanvas.getObjects().length,editing:o.isEditing};
  });
  const titleBefore=await getTitle();
  await p.mouse.dblclick(titleBefore.x,titleBefore.y);
  await p.waitForFunction(()=>canvaCanvas.getObjects().find(x=>x.name==='Main Product Title').isEditing);
  await p.keyboard.press('Control+a');await p.keyboard.insertText('EDITED WHEY');
  await p.waitForFunction(()=>canvaCanvas.getObjects().find(x=>x.name==='Main Product Title').text==='EDITED WHEY');
  const titleAfter=await getTitle();
  for(const k of ['weight','family','size','left','top','count'])assert.equal(titleAfter[k],titleBefore[k],k);
  await p.evaluate(()=>canvaCanvas.getActiveObject().exitEditing());
  await p.locator('#proToolbox [data-pro-tool=text]').click();
  await p.mouse.click(titleAfter.x,titleAfter.y);
  await p.waitForFunction(()=>canvaCanvas.getObjects().find(x=>x.name==='Main Product Title').isEditing);
  assert.equal((await getTitle()).count,titleBefore.count);
  await p.keyboard.press('Control+a');await p.keyboard.insertText(titleBefore.text);
  await p.evaluate(()=>{canvaCanvas.getActiveObject().exitEditing();gomziProV2.setActiveTool('pick');});
  await p.waitForFunction(t=>canvaCanvas.getObjects().find(x=>x.name==='Main Product Title').text===t,titleBefore.text);

  assert.equal(await p.locator('#vectorCommandRibbon').evaluate(el=>getComputedStyle(el).backgroundColor),'rgb(44, 47, 53)');
  assert.ok(await p.locator('#vectorCommandRibbon svg').count()>20);
  assert.equal(await p.evaluate(()=>Math.ceil(4338*boundedThreePreviewScale(4338,1492,4096))),4096);
  assert.ok(await p.evaluate(()=>{const m=boundedThreePreviewScale(8190,1950,8192);return 8190*1950*m*m<=8000001}));
  const preview=await p.evaluate(()=>{const w=canvaCanvas.width,h=canvaCanvas.height,v=canvaCanvas.viewportTransform.slice();const src=getCleanCanvasDataURL(.25,{preview:true});return {src:src.slice(0,22),same:w===canvaCanvas.width&&h===canvaCanvas.height&&v.every((x,i)=>x===canvaCanvas.viewportTransform[i])};});
  assert.deepEqual(preview,{src:'data:image/png;base64,',same:true});

  const color=await p.evaluate(()=>canvaCanvas.backgroundColor);
  await p.locator('#studioThemeToggle').click();
  assert.equal(await p.locator('body').getAttribute('data-studio-theme'),'light');
  await p.locator('#studioThemeToggle').click();
  assert.equal(await p.evaluate(()=>canvaCanvas.backgroundColor),color);
  const width=await p.locator('#canvaStageWrapper').evaluate(el=>el.clientWidth);
  await p.locator('#vectorFocusBtn').click();
  await p.waitForFunction(w=>document.querySelector('#canvaStageWrapper').clientWidth>w,width);
  assert.equal(await p.locator('#vectorInspectorDock').isVisible(),false);
  await p.locator('#vectorFocusBtn').click();
  await p.waitForFunction(()=>document.querySelector('#vectorInspectorDock').clientWidth>0);
  await p.locator('#vectorRibbonTab-ai').click();
  await p.locator('#vectorRibbon-ai [data-pro-cmd=ai_generate]').click();
  assert.equal(await p.locator('#drawerAiTools').isVisible(),true);
  await p.evaluate(()=>{window.originalScene=canvaCanvas.getObjects().slice();});
  await p.locator('#aiPromptInput').fill('Create a GOMZI label');
  await p.locator('#btnGenerateArtwork').click();
  await p.locator('#aiResultWorkflowModal').waitFor({state:'visible'});
  await p.locator('#aiResultTraceBtn').click();
  await p.waitForFunction(()=>canvaCanvas.getActiveObject()?.assetType==='ai_reconstruction');
  assert.equal(await p.evaluate(()=>{const g=canvaCanvas.getActiveObject();return window.originalScene.every(o=>canvaCanvas.getObjects().includes(o))&&g.getObjects().some(o=>o.isNativeVectorText&&o.text==='GOMZI VECTOR')}),true);
  assert.equal(traceCalls,1);
  await p.evaluate(()=>{const g=canvaCanvas.getActiveObject();canvaCanvas.remove(g);});
  await p.locator('#btnGenerateArtwork').click();
  await p.locator('#aiResultWorkflowModal').waitFor({state:'visible'});
  await p.locator('#aiResultAddLayerBtn').click();
  await p.waitForFunction(()=>canvaCanvas.getActiveObject()?.type==='image');
  await p.locator('#vectorRibbon-ai [data-pro-cmd=ai_trace_selected]').click();
  await p.waitForFunction(()=>canvaCanvas.getActiveObject()?.assetType==='ai_reconstruction');
  assert.equal(traceCalls,2);
  assert.equal(await p.evaluate(()=>window.originalScene.every(o=>canvaCanvas.getObjects().includes(o))),true);
  if(process.env.GOMZI_AI_SCREENSHOT)await p.screenshot({path:process.env.GOMZI_AI_SCREENSHOT});
  await p.evaluate(()=>{canvaCanvas.getObjects().filter(o=>!window.originalScene.includes(o)).forEach(o=>canvaCanvas.remove(o));closeStudioDrawer();});
  await p.locator('#vectorRibbonTab-create').click();
  await p.waitForFunction(()=>document.querySelector('#studioLeftPanel').classList.contains('collapsed'));
  await p.locator('#vectorPreviewDockBtn').click();
  assert.equal(await p.locator('#canvaLiveJarPanel').isVisible(),true);
  await p.locator('#vectorObjectsDockBtn').click();
  await p.waitForFunction(()=>!document.querySelector('#vectorObjectsDock').hidden);
  if(process.env.GOMZI_FULL_SCREENSHOT)await p.screenshot({path:process.env.GOMZI_FULL_SCREENSHOT});
  await p.locator('#sidebarNavPhotoStudio').click();
  await p.waitForFunction(()=>document.querySelector('#photoNativeCurrent')?.disabled===false);
  assert.equal(await p.locator('#photoNativeFrame').isVisible(),true);
  assert.equal(await p.locator('#viewDesignStudio').isVisible(),false);
  if(process.env.GOMZI_PHOTO_SCREENSHOT)await p.screenshot({path:process.env.GOMZI_PHOTO_SCREENSHOT});
  await p.locator('#sidebarNavStudio').click();
  assert.equal(await p.locator('#viewDesignStudio').isVisible(),true);
  const svg='<svg xmlns="http://www.w3.org/2000/svg" width="300mm" height="100mm" viewBox="0 0 900 300"><defs><linearGradient id="shade"><stop offset="0" stop-color="#30261d"/><stop offset="1" stop-color="#886746"/></linearGradient></defs><rect id="base" width="900" height="300" fill="#f4efe4"/><g id="artwork"><rect id="bar" x="30" y="30" width="840" height="60" rx="8" fill="url(#shade)"/><g id="details" transform="translate(40 110)"><path id="motif" d="M0 0 L100 0 L150 160 L0 160 Z" fill="#8f9a56"/><rect x="200" width="600" height="160" fill="#d2c6ae"/></g></g></svg>';
  const input={name:'native-fidelity.svg',mimeType:'image/svg+xml',buffer:Buffer.from(svg)};
  const check=await p.evaluate(async src=>{const st=await GomziVectorStudio.stageSvg(src,'fixture.svg',{preserveGroups:true});const v=await GomziVectorStudio.compareAppearance(st);return {passed:v.passed,mean:v.mean,different:v.different,local:v.local,objects:st.objects.map(o=>({name:o.name,type:o.type}))};},svg);
  console.log('SVG geometry fidelity:',JSON.stringify(check));assert.equal(check.passed,true);
  await p.locator('#inputUploadFullLabel').setInputFiles(input);
  await p.waitForFunction(()=>canvaCanvas._vectorSource?.filename==='native-fidelity.svg');
  assert.equal(reconstructionCalls,0);
  assert.equal(await p.evaluate(()=>canvaCanvas._vectorSource.kind),'Native SVG — checked');
  assert.equal(await p.evaluate(()=>Math.round(canvaCanvas._physicalWidthMm)),300);
  assert.equal(await p.evaluate(()=>{const g=canvaCanvas.getObjects().find(o=>o.name==='artwork');return g?.type==='group'&&g.getObjects().some(o=>o.name==='details'&&o.type==='group')}),true);
  if(process.env.GOMZI_SVG_SCREENSHOT)await p.screenshot({path:process.env.GOMZI_SVG_SCREENSHOT});
  const textSvg='<svg xmlns="http://www.w3.org/2000/svg" width="600" height="200"><rect width="600" height="200" fill="#eee"/><text x="20" y="50" font-family="sans-serif" font-size="20"><tspan x="20" y="50" fill="#333">GOMZI</tspan><tspan x="20" y="90" fill="#575">NUTRITION</tspan></text></svg>';
  const textResult=await p.evaluate(async src=>{const a=await GomziVectorStudio.stageSvg(src,'text.svg');return a.objects.filter(o=>o.type==='i-text').map(o=>[o.text,o.fill]);},textSvg);
  assert.deepEqual(textResult,[['GOMZI','#333'],['NUTRITION','#575']]);
  // Prove substantial visual damage is detected and stays outside the document.
  const bad=await p.evaluate(async src=>{const a=await GomziVectorStudio.stageSvg(src,'damaged.svg');a.objects[0].set('fill','#ff0000');return (await GomziVectorStudio.compareAppearance(a)).passed;},svg);
  assert.equal(bad,false);
  // Source-backed PDF should not invoke destructive OCR reconstruction.
  skipPdfVectors=true;
  await p.locator('#inputUploadFullLabel').setInputFiles({name:'source.pdf',mimeType:'application/pdf',buffer:Buffer.from('%PDF-1.7 fixture')});
  await p.waitForFunction(()=>canvaCanvas._vectorSource?.kind==='PDF original appearance');
  assert.equal(await p.evaluate(()=>canvaCanvas.getObjects().length),2);
  assert.equal(await p.evaluate(()=>canvaCanvas.getObjects()[1].pdfSourceText.str),'Original PDF text');
  assert.equal(await p.evaluate(()=>canvaCanvas._physicalWidthMm),50.8);
  assert.equal(reconstructionCalls,0);
  await p.locator('#proInspSearchInput').fill('Original PDF text');
  await p.locator('#proInspTree button[aria-label^="Edit text"]').click();
  await p.waitForFunction(()=>canvaCanvas.getObjects().some(o=>o.text==='EDITED PDF TEXT'));
  assert.equal(await p.evaluate(()=>canvaCanvas.getObjects()[0].isLockedArtwork),true);
  await p.locator('#proInspSearchInput').fill('');
  if(process.env.GOMZI_PDF_SCREENSHOT)await p.screenshot({path:process.env.GOMZI_PDF_SCREENSHOT});
  skipPdfVectors=false;
  pdfVectorMode='match';
  await p.locator('#inputUploadFullLabel').setInputFiles({name:'vector.pdf',mimeType:'application/pdf',buffer:Buffer.from('%PDF-1.7 fixture')});
  await p.locator('#pdfVectorChoice').waitFor({state:'visible'});
  await p.locator('#pdfVectorChoice button[value=vector]').click();
  await p.waitForFunction(()=>canvaCanvas._vectorSource?.kind==='PDF source vectors — checked');
  assert.equal(await p.evaluate(()=>canvaCanvas.getObjects()[0].type),'rect');
  assert.equal(await p.evaluate(()=>canvaCanvas.getObjects()[1].pdfSourceText.str),'Original PDF text');
  pdfVectorMode='mismatch';
  await p.locator('#inputUploadFullLabel').setInputFiles({name:'vector-mismatch.pdf',mimeType:'application/pdf',buffer:Buffer.from('%PDF-1.7 fixture')});
  await p.waitForFunction(()=>canvaCanvas._vectorSource?.filename==='vector-mismatch.pdf');
  assert.equal(await p.evaluate(()=>canvaCanvas._vectorSource.kind),'PDF original appearance');
  assert.equal(await p.locator('#pdfVectorChoice').isVisible(),false);
  await p.locator('#inputUploadFullLabel').setInputFiles(input);
  await p.waitForFunction(()=>canvaCanvas._vectorSource?.filename==='native-fidelity.svg');
  const mismatch='<svg xmlns="http://www.w3.org/2000/svg" width="600" height="200"><rect width="600" height="200" fill="#fff"/><text x="15" y="145" font-family="sans-serif" font-size="100" textLength="560" lengthAdjust="spacingAndGlyphs">WIDE</text></svg>';
  await p.locator('#universalDesignFileInput').setInputFiles({name:'needs-review.svg',mimeType:'image/svg+xml',buffer:Buffer.from(mismatch)});
  await p.locator('#nativeSvgReviewDialog').waitFor({state:'visible'});
  assert.equal(await p.evaluate(()=>canvaCanvas._vectorSource.filename),'native-fidelity.svg');
  if(process.env.GOMZI_REVIEW_SCREENSHOT)await p.screenshot({path:process.env.GOMZI_REVIEW_SCREENSHOT});
  await p.locator('#nativeSvgAcceptProtected').click();
  await p.waitForFunction(()=>canvaCanvas._vectorSource?.kind==='SVG protected appearance');
  assert.equal(await p.evaluate(()=>canvaCanvas.getObjects()[0].assetType),'protected_svg');
  assert.equal(reconstructionCalls,0);
  await p.locator('#vectorRibbonTab-create').click();
  await p.locator('[data-pro-cmd=source_svg_edit]').click();
  await p.locator('#sourceSvgEditor').waitFor({state:'visible'});
  await p.locator('#sourceSvgElement').selectOption({label:'text · WIDE'});
  await p.locator('#sourceSvgText').fill('SOURCE EDIT');
  await p.locator('#sourceSvgFill').fill('#ba5522');
  await p.locator('#sourceSvgProperty').selectOption('font-size');
  await p.locator('#sourceSvgPropertyValue').fill('72');
  await p.locator('#sourceSvgApply').click();
  await p.waitForFunction(()=>document.querySelector('#sourceSvgStatus').textContent.includes('Source updated'));
  assert.equal(await p.evaluate(()=>{const raw=readSourceSvgImage(getSourceSvgLayer());return raw.includes('SOURCE EDIT')&&raw.includes('textLength="560"')&&raw.includes('#ba5522')&&raw.includes('font-size="72"')}),true);
  await p.locator('#sourceSvgClose').click();
  assert.deepEqual(errors,[]);
  console.log('PASS: graphite/light switching preserves artwork colors, local icons, both SVG upload entry points, nested groups, original physical size, positioned text, sampled visual fidelity gate, protected source fallback and direct source text/paint editing.');
  console.log('PASS: production Design Studio template, focus canvas, AI generation + trace + selected raster trace, dock switching, native Photo Studio and back in Chromium (API stubs).');
 }finally{if(browser)await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
