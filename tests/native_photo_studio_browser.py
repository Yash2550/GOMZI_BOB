"""Real Chromium integration with synthetic PNGs; unrelated server endpoints are stubbed."""
import base64
import io
import json
import os
import tempfile
from pathlib import Path
from jinja2 import Environment, FileSystemLoader
from PIL import Image
from playwright.sync_api import sync_playwright
from psd_tools import PSDImage


def run(browser, role, folder):
    page = browser.new_page(viewport={"width":1600,"height":900}, accept_downloads=True)
    page.set_default_timeout(20000)
    errors, jobs, remote_requests = [], [], []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('dialog', lambda d: d.accept())
    html = Environment(loader=FileSystemLoader('templates')).get_template('index.html').render(
        current_user=dict(full_name='Gomzi',role=role.upper()), workspace_mode=role, csrf_token=lambda:'test')
    def route(r):
        url=r.request.url
        if not url.startswith('http://localhost/'):
            remote_requests.append(url)
            return r.abort()
        path=url.split('?')[0].removeprefix('http://localhost/')
        if path.startswith('design-studio'):
            return r.fulfill(body=html,content_type='text/html')
        if (path == 'static/photo_editor.html' or path.startswith(('static/js/','static/css/'))) and Path(path).is_file():
            return r.fulfill(path=path)
        if path == 'api/ai/providers':
            return r.fulfill(json=dict(success=True,providers=[]))
        if path == 'api/photoshop/status':
            return r.fulfill(json={'available':True})
        if path == 'api/canva/ocr-jobs':
            jobs.append(1)
            return r.fulfill(json=dict(success=True,job_id='native'))
        if path == 'api/canva/ocr-jobs/native':
            return r.fulfill(json=dict(status='completed',result=dict(success=True,image_width=192,image_height=96,
                regions=[dict(text='1.5',left=25,top=20,width=30,height=13,conf=.9)])))
        return r.fulfill(status=404,json={})
    page.route('**/*',route)
    page.goto('http://localhost/design-studio#photo-studio')
    page.wait_for_function("!!canvaCanvas && document.getElementById('photoNativeCurrent').disabled===false")
    assert page.is_visible('#photoNativeFrame')
    assert page.is_hidden('#photoBasic')
    def enter():
        if page.evaluate("document.getElementById('mainAppSidebar').classList.contains('collapsed')"):
            page.click('#topSidebarToggleBtn')
        page.click('#sidebarNavPhotoStudio')
        page.wait_for_selector('#photoNativeFrame')
    frame=page.frame(url=lambda u: '/static/photo_editor.html' in u)
    assert frame is not None
    assert frame.locator('#hopen').is_visible()
    assert frame.evaluate("typeof AGPSD.readPsd==='function' && typeof AGPSD.writePsd==='function'")
    # Verify a sibling or parent cannot forge a ready/save message.
    page.evaluate("""window.postMessage({type:'gomzi-photo:save',name:'forged'},location.origin)""")
    assert page.locator('#photoNativeLayer').is_disabled()
    im=Image.new('RGBA',(192,96),(45,46,47,255))
    im.paste((245,245,245,255),(65,30,82,44))
    im.paste((190,40,45,255),(150,15,165,80))
    raw=io.BytesIO()
    im.save(raw, 'PNG')
    with page.expect_file_chooser() as choice:
        frame.click('#hopen')
    choice.value.set_files(dict(name='Synthetic.png',mimeType='image/png',buffer=raw.getvalue()))
    frame.wait_for_function("D && D.w===192 && D.h===96")
    # Exercise real worker, selection and history on the imported layer.
    result=frame.evaluate("""async () => {
        unlock(AL());
        const before=Array.from(g2(AL().canvas).getImageData(0,0,D.w,D.h).data);
        const a=new Uint8ClampedArray(D.w*D.h);
        for(let y=30;y<44;y++)for(let x=65;x<82;x++)a[y*D.w+x]=255;
        setSel(a);await aware(D.sel,{avoid:true,adapt:true});
        const after=Array.from(g2(AL().canvas).getImageData(0,0,D.w,D.h).data);
        let outside=0,restored=0;
        for(let i=0;i<a.length;i++){
          if(!a[i])for(let c=0;c<4;c++)outside+=before[i*4+c]!==after[i*4+c];
          else restored+=after[i*4]<80;
        }
        undo();const undoOK=Array.from(g2(AL().canvas).getImageData(0,0,D.w,D.h).data).every((v,i)=>v===before[i]);
        redo();const redoOK=Array.from(g2(AL().canvas).getImageData(0,0,D.w,D.h).data).every((v,i)=>v===after[i]);
        setSel(null);
        return {outside,restored,undoOK,redoOK};
    }""")
    assert result['outside']==0 and result['restored']==17*14 and result['undoOK'] and result['redoOK'], result
    # The app receives the actual PNG and editable project only by explicit action.
    frame.click('#send')
    page.wait_for_function("!document.getElementById('photoNativeProject').disabled")
    assert '192 × 96' in page.inner_text('#photoNativeStatus')
    with page.expect_download() as dl:
        page.click('#photoNativeProject')
    out=folder/(role+'.gomzi')
    dl.value.save_as(out)
    data=json.loads(out.read_text())
    assert data['gomzi']==1 and (data['w'],data['h'])==(192,96)
    restored=Image.open(io.BytesIO(base64.b64decode(data['layers'][0]['canvas'].split(',')[1])))
    assert restored.getpixel((70,35))[0]<80 and restored.getpixel((155,20))==(190,40,45,255)
    # Real PSD output is independently parsed.
    bs=frame.evaluate("async () => Array.from(new Uint8Array(await toPsd(D).arrayBuffer()))")
    psd=PSDImage.open(io.BytesIO(bytes(bs)))
    assert psd.size==(192,96)
    # Reference-style editable typography and gold layer effects, through real UI.
    frame.locator('#tools').get_by_role('button',name='Type',exact=True).click()
    position=frame.evaluate("({x:D.px+30*D.z,y:D.py+65*D.z})")
    frame.locator('#ov').click(position=position)
    edit=frame.get_by_role('textbox',name='Text',exact=True)
    edit.fill('MASS')
    edit.press('Control+Enter')
    assert frame.evaluate("AL().text.str==='MASS'")
    frame.get_by_role('button',name='Layer Style',exact=True).click()
    frame.get_by_role('dialog',name='Layer Style').get_by_label('Ready style').select_option('gold')
    frame.get_by_role('dialog',name='Layer Style').get_by_role('button',name='OK',exact=True).click()
    assert frame.evaluate("AL().text.str==='MASS' && AL().fx.grad.on && AL().fx.grad.c2==='#e0a92e'")
    frame.evaluate("document.getElementById('toast').hidden=true")
    frame.click('#send')
    frame.wait_for_function("!document.getElementById('toast').hidden && document.getElementById('toast').textContent.startsWith('Snapshot received.')")
    page.wait_for_function("!document.getElementById('photoNativeProject').disabled")
    with page.expect_download() as styled:
        page.click('#photoNativeProject')
    styled_path=folder/(role+'-styled.gomzi')
    styled.value.save_as(styled_path)
    styled_data=json.loads(styled_path.read_text())
    assert any(l.get('text',{}).get('str')=='MASS' and l['fx']['grad']['on']
               for l in styled_data['layers'] if l.get('text'))
    if os.getenv('NATIVE_PHOTO_SCREENSHOT'):
        page.screenshot(path=os.path.join(os.environ['NATIVE_PHOTO_SCREENSHOT'],role+'-native.png'))
    # Mode switching does not destroy the native document; explicit snapshot handoff keeps old layout.
    page.click('#photoBasicMode')
    assert page.is_visible('#photoPick')
    page.click('#photoNativeMode')
    assert frame.evaluate("D.w===192 && D.h===96")
    before=page.evaluate('canvaCanvas.size()')
    page.click('#photoNativeLayer')
    page.wait_for_function("canvaCanvas.getObjects().some(o=>o.name==='Synthetic-native.png')")
    assert page.evaluate('canvaCanvas.size()')==before+1
    enter()
    page.evaluate("activeProjectId=window.activeProjectId='saved-old'")
    page.click('#photoNativeOcr')
    page.wait_for_function("canvaCanvas.getObjects().some(o=>o.isOcrHotspot)")
    assert len(jobs)==1 and page.evaluate('activeProjectId===null && window.activeProjectId===null')
    enter()
    page.click('#photoNativeCurrent')
    page.wait_for_function("document.getElementById('photoNativeStatus').textContent==='Current design opened as a copy.'")
    assert not errors, errors
    assert not any('photopea.com' in url for url in remote_requests)
    print(role, 'Native editor import, worker fill, undo/redo, PNG/project/PSD export, gold editable type, modes, layer and OCR handoff OK',flush=True)
    page.close()


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as folder,sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.getenv('CHROMIUM'))
        for role in ('admin','customer'):
            run(browser,role,Path(folder))
        browser.close()
