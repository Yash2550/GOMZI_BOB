"""Real-browser PSD fidelity (optional private source via PSD_SOURCE, never committed)."""
import base64
import io
import os
from pathlib import Path

import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright
from psd_tools import PSDImage


def pixels(url):
    return np.array(Image.open(io.BytesIO(base64.b64decode(url.split(',')[1]))).convert('RGBA'))


def run(browser, dpr):
    page = browser.new_page(viewport={'width': 1600, 'height': 900}, device_scale_factor=dpr)
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('console',lambda m: print('console',m.type,m.text[:200],flush=True) if m.type=='error' else None)
    page.set_default_timeout(15000)
    def serve(r):
        path = r.request.url.removeprefix('http://localhost/').split('?')[0]
        if path == 'host':
            return r.fulfill(content_type='text/html; charset=utf-8', body="""<style>html,body,main{margin:0;height:100%}</style>
              <main class="app-main"></main><script>window.switchMainView=()=>{};window.WORKSPACE_MODE='admin';
              window.canvaCanvas={getObjects:()=>[]}</script>
              <script src="/static/js/gomzi_photo_studio.js"></script>""")
        if path.startswith('static/') and Path(path).is_file():
            return r.fulfill(path=path)
        return r.fulfill(status=404)
    page.route('**/*', serve)
    page.goto('http://localhost/host')
    page.evaluate('GomziPhotoStudio.open()')
    frame = page.frame_locator('iframe[title="GOMZI Photo Editor"]')
    frame.locator('#hopen').wait_for()
    inner = page.frame(url=lambda u: '/static/photo_editor.html' in u)
    inner.wait_for_function("typeof mk==='function' && typeof AGPSD!=='undefined' && typeof b64==='function'")
    # Make a layered PSD with differently colored one-pixel stripes and merged composite.
    def generate(mismatch=False):
        return base64.b64decode(inner.evaluate("""async mismatch=>{
          const c=mk(320,180),g=g2(c);g.fillStyle='#f6f3ec';g.fillRect(0,0,c.width,c.height);
          for(let i=0;i<c.width;i+=2){g.fillStyle='#422518';g.fillRect(i,0,1,c.height)}
          const merge=cp(c);if(mismatch){g2(merge).fillStyle='#ff00ff';g2(merge).fillRect(10,10,1,1)}
          return (await b64(new Blob([AGPSD.writePsd({width:c.width,height:c.height,canvas:merge,children:[{name:'Artwork',canvas:c}]})]))).split(',')[1]
        }""", mismatch))
    def open_bytes(raw, name):
        page.locator('#gomziPhotoStudioView input[type=file]').set_input_files(dict(name=name,mimeType='image/vnd.adobe.photoshop',buffer=raw))
        try:
            page.wait_for_function("(name)=>document.querySelector('.gps-status').textContent.startsWith(name+' ·')", arg=name)
        except Exception:
            print('Host:',page.locator('.gps-status').inner_text(),'frame:',inner.evaluate("({doc:D?.name,toast:document.getElementById('toast').textContent})"),'errors',errors,flush=True)
            raise
    print(f'DPR {dpr}: generating fixture',flush=True)
    raw = generate()
    print('Opening fixture',flush=True)
    open_bytes(raw, 'synthetic.psd')
    assert 'exact PSD pixel match' in page.locator('.gps-status').inner_text()
    expected = np.array(PSDImage.open(io.BytesIO(raw)).topil().convert('RGBA'))
    assert np.array_equal(expected, pixels(inner.evaluate('flat(D).toDataURL()')))
    frame.locator('#actualPixels').click()
    inner.wait_for_function("D.z*devicePixelRatio===1 && Number.isInteger(D.px*devicePixelRatio) && Number.isInteger(D.py*devicePixelRatio)")
    inner.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
    # The visible image pixels must match source pixels one-for-one without interpolation.
    pos = inner.evaluate("({x:Math.round(D.px*devicePixelRatio),y:Math.round(D.py*devicePixelRatio),w:cv.width,h:cv.height})")
    actual = pixels(inner.evaluate("cv.toDataURL()"))
    x,y,w,h = (pos[k] for k in ('x','y','w','h'))
    left,top,right,bottom=max(0,x),max(0,y),min(w,x+320),min(h,y+180)
    assert right>left and bottom>top
    assert np.array_equal(actual[top:bottom,left:right],expected[top-y:bottom-y,left-x:right-x])
    assert frame.locator('#zv').inner_text()=='100%'
    frame.locator('#fitView').click()
    assert np.array_equal(expected,pixels(inner.evaluate('flat(D).toDataURL()')))
    print('Actual pixel check passed',flush=True)
    # Mismatching merged composite must be explicitly disclosed and available separately.
    open_bytes(generate(True),'mismatch.psd')
    assert 'composite differs' in page.locator('.gps-status').inner_text()
    assert inner.evaluate('D.psdImport.changed')==1
    frame.locator('#psdReference').click()
    assert pixels(inner.evaluate('flat(D).toDataURL()'))[10,10,:3].tolist()==[255,0,255]
    frame.locator('#tabs').get_by_text('synthetic',exact=True).click()
    inner.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
    assert np.array_equal(expected,pixels(inner.evaluate('comp.toDataURL()')))
    # Actual source optional; its bytes, name, and pixels stay out of the repository.
    if os.getenv('PSD_SOURCE'):
        source=Path(os.environ['PSD_SOURCE'])
        open_bytes(source.read_bytes(),'source.psd')
        expected=np.array(PSDImage.open(source).topil().convert('RGBA'))
        actual=pixels(inner.evaluate('flat(D).toDataURL()'))
        changed=int(np.any(actual!=expected,axis=2).sum())
        assert changed==0
        assert inner.evaluate('D.layers.length')==len(PSDImage.open(source))
        print(f'Actual PSD: {expected.shape[1]}x{expected.shape[0]}, {changed} changed pixels, DPR {dpr}')
    assert not errors, errors
    # Real Photoshop worker must preserve the supplied measured resolution.
    data = inner.evaluate("""async()=>{
        const c=new OffscreenCanvas(32,16),g=c.getContext('2d');g.fillStyle='#395221';g.fillRect(0,0,32,16);
        const bitmap=c.transferToImageBitmap();const worker=new Worker('/static/js/photoshop_worker.js');
        const r=await new Promise((ok,no)=>{worker.onmessage=e=>ok(e.data);worker.onerror=no;worker.postMessage({width:32,height:16,layers:[{name:'Test',bitmap}],dpi:287.5},[bitmap])});
        worker.terminate();if(r.error)throw Error(r.error);return Array.from(new Uint8Array(await r.blob.arrayBuffer()))
    }""")
    psd=PSDImage.open(io.BytesIO(bytes(data)))
    from psd_tools.constants import Resource
    resolution=psd.image_resources.get_data(Resource.RESOLUTION_INFO)
    assert abs(resolution.horizontal/65536-287.5)<.01, resolution
    print(f'DPR {dpr}: source pixels, actual-pixel display, mismatch/reference, tab switch, worker PPI and host acknowledgement passed')
    page.close()


if __name__=='__main__':
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM'),args=['--no-sandbox'])
        for dpr in (1,2):
            run(browser,dpr)
        browser.close()
