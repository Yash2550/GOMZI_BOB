// Full production template in real Chromium. Network APIs are intentionally
// stubbed; no credentials, production DB or paid provider calls are involved.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {execFileSync}=require('node:child_process'),{chromium}=require('playwright');
const root=path.resolve(__dirname,'..');
const html=execFileSync('python3',['-c',`from jinja2 import Environment, FileSystemLoader
print(Environment(loader=FileSystemLoader('templates')).get_template('index.html').render(current_user=dict(full_name='GOMZI',role='ADMIN'),workspace_mode='admin',csrf_token=lambda:'test'))`],{cwd:root,maxBuffer:4*1024*1024,encoding:'utf8'});
(async()=>{
 let browser;
 try{
  browser=await chromium.launch({headless:true,args:['--no-sandbox']});
  const p=await browser.newPage({viewport:{width:1920,height:1080}}),errors=[];
  p.on('pageerror',e=>errors.push(e.message));
  await p.route('**/*',async route=>{
   const u=new URL(route.request().url());
   if(u.origin!=='http://localhost')return route.abort();
   if(u.pathname==='/design-studio'||u.pathname==='/')return route.fulfill({body:html,contentType:'text/html'});
   if(u.pathname.startsWith('/static/')){
    const f=path.resolve(root,'.'+u.pathname);
    if(f.startsWith(root+path.sep)&&fs.existsSync(f)&&fs.statSync(f).isFile())return route.fulfill({path:f});
   }
   if(u.pathname==='/api/ai/providers')return route.fulfill({json:{success:true,providers:[]}});
   if(u.pathname==='/api/photoshop/status')return route.fulfill({json:{available:false}});
   return route.fulfill({status:404,json:{}});
  });
  await p.goto('http://localhost/design-studio');
  await p.waitForFunction(()=>document.querySelector('#proEngineModeTag')?.textContent==='Vector Studio V5 · Ready');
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
  await p.locator('[data-drawer=aitools]').click();
  assert.equal(await p.locator('#drawerAiTools').isVisible(),true);
  await p.evaluate(()=>closeStudioDrawer());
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
  console.log('PASS: production Design Studio template, focus canvas, AI drawer, dock switching, native Photo Studio and back in Chromium (API stubs).');
 }finally{if(browser)await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
