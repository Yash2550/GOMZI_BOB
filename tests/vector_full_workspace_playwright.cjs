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
  const tile=require('@napi-rs/canvas').createCanvas(180,60),ctx=tile.getContext('2d');
  ctx.fillStyle='#e9f0d4';ctx.fillRect(0,0,180,60);ctx.fillStyle='#32451c';ctx.fillRect(10,10,160,40);
  const png=tile.toDataURL('image/png');let traceCalls=0;
  await p.route('**/*',async route=>{
   const u=new URL(route.request().url());
   if(u.origin!=='http://localhost')return route.abort();
   if(u.pathname==='/design-studio'||u.pathname==='/')return route.fulfill({body:html,contentType:'text/html'});
   if(u.pathname.startsWith('/static/')){
    const f=path.resolve(root,'.'+u.pathname);
    if(f.startsWith(root+path.sep)&&fs.existsSync(f)&&fs.statSync(f).isFile())return route.fulfill({path:f});
   }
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
  await p.waitForFunction(()=>document.querySelector('#proEngineModeTag')?.textContent==='Design Studio V6 · Ready');
  assert.equal(await p.locator('#viewDesignStudio').isVisible(),true);
  assert.equal(await p.locator('#studioLeftPanel').evaluate(el=>el.classList.contains('collapsed')),true);
  assert.equal(await p.locator('#canvaLiveJarPanel').isVisible(),false);
  assert.equal(await p.locator('#vectorObjectsDock').isVisible(),true);
  await p.waitForFunction(()=>canvaCanvas.getObjects().length>0);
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
  assert.deepEqual(errors,[]);
  console.log('PASS: production Design Studio template, focus canvas, AI generation + trace + selected raster trace, dock switching, native Photo Studio and back in Chromium (API stubs).');
 }finally{if(browser)await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
