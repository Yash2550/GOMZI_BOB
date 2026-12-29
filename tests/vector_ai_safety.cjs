// Test actual studio_ai.js asynchronous control flow with explicit provider/DOM
// test doubles. These are not live provider or browser tests.
const vm=require('node:vm'),fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const elements=new Map(),events=[],opened=[],layered=[];
const get=id=>{if(!elements.has(id))elements.set(id,{style:{},value:'test',disabled:false});return elements.get(id);};
const context={window:{},document:{getElementById:get},console,setTimeout,clearTimeout,canvaCanvas:{_activeDocId:'docA'},historyIndex:1,
  confirm:()=>true,getCleanCanvasDataURL:()=> 'data:image/png;base64,test',
  showToast:(msg)=>events.push(msg),openImageAsFullLabel:(...args)=>opened.push(args),addStickerToCanvas:(...args)=>layered.push(args),
  fetch:async()=>({ok:true,json:async()=>({success:true,edited_image_url:'/static/result.png'})})};
vm.createContext(context);vm.runInContext(fs.readFileSync(path.resolve(__dirname,'../static/js/studio_ai.js'),'utf8'),context);
(async()=>{
 const edit=context.executeNonDestructiveAiEdit;
 await edit('replace','test');
 assert.equal(get('aiBeforeAfterModal').style.display,'flex');assert.equal(opened.length,0);
 get('btnRejectAiEdit').onclick();assert.equal(opened.length,0);
 await edit('replace','test');get('btnAiEditAddLayer').onclick();assert.equal(layered.length,1);assert.equal(opened.length,0);
 await edit('replace','test');get('btnAcceptAiEdit').onclick();assert.equal(opened.length,1);assert.equal(opened[0][2].newPhotoDocument,true);
 await edit('replace','test');context.historyIndex++;get('btnAcceptAiEdit').onclick();assert.equal(opened.length,1);assert.match(events.at(-1),/changed/i);
 let resolve;context.fetch=()=>new Promise(r=>resolve=r);
 const pending=edit('replace','test');context.canvaCanvas._activeDocId='docB';resolve({ok:true,json:async()=>({success:true,edited_image_url:'/static/result.png'})});await pending;
 assert.match(events.at(-1),/changed/i);assert.equal(opened.length,1);
 context.fetch=async()=>({ok:true,json:async()=>({success:true,fabric_json:{objects:[]}})});await edit('digitize','test');
 assert.match(events.at(-1),/no complete editable/i);
 assert.equal(get('btnGenerateArtwork').disabled,false);
 console.log('PASS: AI preview/reject, add variant layer, new-design acceptance, stale page response/acceptance, empty digitized scene, button recovery (mock provider).');
})().catch(e=>{console.error(e.stack);process.exitCode=1});
