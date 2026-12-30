// Run with Node + playwright + a real installed Chromium. No fake browser results.
// Usage: CHROMIUM_EXECUTABLE=/path/to/chrome GOMZI_SCREENSHOT=/path/to/result.png node tests/vector_ops_playwright.cjs
const http=require('node:http'),fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),{chromium}=require('playwright');
const root=path.resolve(__dirname,'..');
const server=http.createServer((req,res)=>{
 const url=new URL(req.url,'http://localhost'),p=path.resolve(root,'.'+url.pathname);
 if(!p.startsWith(root+path.sep)||!/^\/(static|tests|templates)\//.test(url.pathname)){res.writeHead(404).end();return;}
 fs.readFile(p,(err,data)=>{if(err){res.writeHead(404).end();return;}res.setHeader('Content-Type',({'.js':'text/javascript','.html':'text/html','.css':'text/css'})[path.extname(p)]||'application/octet-stream');res.end(data);});
});
(async()=>{
 await new Promise(r=>server.listen(0,'127.0.0.1',r));let b;
 try {
  const executablePath=process.env.CHROMIUM_EXECUTABLE||undefined;
  b=await chromium.launch({executablePath,headless:true,args:['--no-sandbox']});
  const p=await b.newPage({viewport:{width:1350,height:880}}),errors=[];p.on('pageerror',e=>errors.push(e.message));
  await p.goto('http://127.0.0.1:'+server.address().port+'/tests/vector_ops_browser.html');
  await p.waitForFunction(()=>window.ready||window.fixtureError);
  assert.equal(await p.evaluate(()=>window.fixtureError),undefined);
  async function cmd(name){await p.locator('[data-menu=vector] .pro-menu-trigger').click();await p.locator('[data-menu=vector] [data-pro-cmd='+name+']').click();}
  assert.equal(await p.locator('#proEngineModeTag').innerText(),'Design Studio V7 · Ready');
  assert.equal(await p.locator('#drawerVector').isVisible(),true);
  await p.locator('#vectorRibbonTab-arrange').click();
  await p.locator('#vectorRibbon-arrange [data-pro-cmd=align_left]').click();
  assert.equal(await p.evaluate(()=>{const [a,b]=canvaCanvas.getActiveObjects();return Math.abs(a.getBoundingRect(true,true).left-b.getBoundingRect(true,true).left)<.001}),true);
  await p.evaluate(()=>seedShapes());
  await p.evaluate(()=>{const [a]=canvaCanvas.getActiveObjects();canvaCanvas.discardActiveObject();canvaCanvas.setActiveObject(a);gomziProV2.executeCommand('zoom_selection');});
  assert.equal(await p.evaluate(()=>{const a=canvaCanvas.getActiveObject().getBoundingRect(true,true),v=canvaCanvas.viewportTransform;return Math.abs((a.left+a.width/2)*v[0]+v[4]-canvaCanvas.width/2)<.001}),true);
  await p.locator('#vectorRibbonTab-text').click();
  await p.locator('#vectorRibbon-text [data-pro-cmd=gradient_settings]').click();
  await p.locator('[name=kind]').selectOption('radial');await p.locator('[name=start]').fill('#dd9933');
  await p.locator('#gomziVectorDialogApply').click();
  await p.waitForFunction(()=>canvaCanvas.getActiveObject()?.fill?.type==='radial');
  assert.equal(await p.evaluate(()=>canvaCanvas.getActiveObject().fill.colorStops[0].color),'#dd9933');
  await p.evaluate(()=>{canvaCanvas.setViewportTransform([1,0,0,1,0,0]);seedShapes();});
  await p.locator('#vectorRibbonTab-shape').click();
  assert.equal(await p.locator('#vectorRibbon-shape').isVisible(),true);
  await p.locator('#vectorRibbon-shape [data-pro-cmd=vec_union]').click();
  await p.waitForFunction(()=>canvaCanvas.getObjects().length===1&&canvaCanvas.getObjects()[0].type==='path');
  await p.evaluate(()=>{canvaCanvas.clear();const o=new fabric.Ellipse({left:90,top:90,rx:60,ry:40,fill:'#789b32',strokeWidth:0,angle:20});canvaCanvas.add(o);canvaCanvas.setActiveObject(o);});
  await p.locator('#vectorRibbon-shape [data-pro-cmd=vec_to_curves]').click();
  await p.waitForFunction(()=>canvaCanvas.getActiveObject()?.type==='path'&&canvaCanvas.getActiveObject().path.some(r=>r[0]==='C'));
  await p.evaluate(()=>{const a=canvaCanvas.getActiveObject(),b=new fabric.Circle({left:130,top:100,radius:55,fill:'#acc435',strokeWidth:0});canvaCanvas.discardActiveObject();canvaCanvas.add(b);canvaCanvas.setActiveObject(new fabric.ActiveSelection([a,b],{canvas:canvaCanvas}));});
  await p.locator('#vectorRibbon-shape [data-pro-cmd=vec_curve_boolean]').click();
  await p.locator('#gomziVectorDialogApply').click();
  await p.waitForFunction(()=>canvaCanvas.getObjects().length===3&&canvaCanvas.getActiveObject().name.includes('Approximate curve'));
  await p.locator('#vectorRibbonTab-arrange').click();
  await p.locator('#vectorRibbon-arrange [data-pro-cmd=vec_repeat]').click();
  await p.locator('[name=count]').fill('2');await p.locator('#gomziVectorDialogApply').click();
  await p.waitForFunction(()=>canvaCanvas.getObjects().length===5);
  await p.evaluate(()=>{const shapes=seedShapes();canvaCanvas.discardActiveObject();canvaCanvas.setActiveObject(shapes[0]);});
  await p.locator('#drawerVector [data-pro-cmd=vec_contour]').click();await p.locator('[name=d]').fill('20');await p.locator('#gomziVectorDialogApply').click();
  await p.waitForFunction(()=>canvaCanvas.getObjects().length===3);
  await p.locator('#drawerVector [data-pro-cmd=add_page]').click();await p.waitForFunction(()=>canvaCanvas.getObjects().length===0&&gomziProV2.getState().currentPageIdx===1);
  await cmd('vec_star');await p.locator('[name=sides]').fill('7');await p.locator('#gomziVectorDialogApply').click();
  await p.waitForFunction(()=>canvaCanvas.getObjects().length===1&&canvaCanvas.getObjects()[0].points.length===14);
  await p.locator('[data-page-idx="0"]').click();await p.waitForFunction(()=>canvaCanvas.getObjects().length===3&&gomziProV2.getState().currentPageIdx===0);
  const pages=await p.evaluate(()=>gomziProV2.serializePages());
  assert.equal(pages.pages.length,2);assert.equal(pages.pages[1].json.objects[0].points.length,14);
  assert.deepEqual(errors,[]);
  if(process.env.GOMZI_SCREENSHOT)await p.screenshot({path:process.env.GOMZI_SCREENSHOT,fullPage:true});
  console.log('PASS: clicked production Vector drawer and menu, union, contour dialog, page switching and custom star in Chromium.');
 }finally{if(b)await b.close();server.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
