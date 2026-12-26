"""Exercise the actual sidebar, raster editor, download and handoff in Chromium."""
import io
import os
import tempfile
from pathlib import Path

from jinja2 import Environment, FileSystemLoader
from PIL import Image
from playwright.sync_api import sync_playwright


def run(browser, role, folder):
    page = browser.new_page(viewport={"width":1915, "height":946}, accept_downloads=True)
    page.set_default_timeout(9000)
    errors, jobs, saves = [], [], []
    page.on('pageerror',lambda e: errors.append(str(e)))
    page.on('dialog',lambda d: d.accept())
    html = Environment(loader=FileSystemLoader('templates')).get_template('index.html').render(
        current_user=dict(full_name="Gomzi", role=role.upper()), workspace_mode=role, csrf_token=lambda:'test')

    def route(r):
        path = r.request.url.split('?')[0].removeprefix('http://localhost/')
        if path.startswith('design-studio'):
            return r.fulfill(body=html,content_type='text/html')
        if (path == 'static/photo_editor.html' or path.startswith(('static/js/', 'static/css/'))) and Path(path).is_file():
            return r.fulfill(path=path)
        if path=='api/ai/providers':
            return r.fulfill(json=dict(success=True,providers=[]))
        if path=='api/photoshop/status':
            return r.fulfill(json={'available':True})
        if path=='api/canva/ocr-jobs':
            jobs.append(1)
            return r.fulfill(json=dict(success=True,job_id='photo'))
        if path=='api/canva/ocr-jobs/photo':
            return r.fulfill(json=dict(status='completed',result=dict(success=True,image_width=1600,image_height=496,
                regions=[dict(text='1.5',left=25,top=20,width=30,height=13,conf=.9)])))
        if 'projects' in path and r.request.method in ('POST','PUT'):
            saves.append(path)
        return r.fulfill(status=404,json={})

    page.route('**/*',route)
    page.goto('http://localhost/design-studio')
    page.wait_for_function("!!window.openPhotoWorkspace && !!canvaCanvas")
    def enter():
        if page.evaluate("document.getElementById('mainAppSidebar').classList.contains('collapsed')"):
            page.click('#topSidebarToggleBtn')
        page.click('#sidebarNavPhotoStudio')
        assert page.locator('.app-view.active').count()==1
        assert page.is_visible('#viewPhotoStudio')
        assert page.is_hidden('#proMenuBar')
    enter()
    assert page.is_visible('#photoNativeFrame')
    page.click('#photoBasicMode')
    assert page.is_visible('#photoPick')
    page.evaluate("switchMainView('missing-view')")
    assert page.is_visible('#viewPhotoStudio')
    page.reload()
    page.wait_for_selector('#photoNativeMode')
    page.click('#photoBasicMode')
    page.wait_for_selector('#photoPick')
    if role == 'admin':
        page.wait_for_selector('#photoPs')
    else:
        assert page.is_hidden('#photoPs')
    if os.getenv('PHOTO_QA'):
        page.screenshot(path=role+'-welcome.png')
    page.click('#photoCurrent')
    page.wait_for_selector('#photoCanvas')
    before=page.evaluate("canvaCanvas.size()")
    raw=io.BytesIO()
    im=Image.new('RGB',(1600,496),'#297848')
    im.paste('#fcbd15',(0,0,500,496))
    im.save(raw,'PNG')
    upload=dict(name='Label.png',mimeType='image/png',buffer=raw.getvalue())
    with page.expect_file_chooser() as choice:
        page.click('#photoOpen')
    choice.value.set_files(upload)
    page.wait_for_function("document.getElementById('photoSize').textContent==='1600 × 496 px'")
    if os.getenv('PHOTO_QA'):
        photo=Path(os.environ['PHOTO_QA'])
        page.set_input_files('#photoFile',photo)
        page.wait_for_function("name=>document.getElementById('photoFileName').textContent===name",arg=photo.name)
        page.screenshot(path=role+'-photo.png')
        if os.getenv('PSD_QA'):
            page.set_input_files('#photoFile',Path(os.environ['PSD_QA']))
            page.wait_for_function("document.getElementById('photoStatus').textContent.includes('Merged preview')")
        page.set_input_files('#photoFile',upload)
        page.wait_for_function("document.getElementById('photoFileName').textContent==='Label.png'")
    page.locator('#ph-brightness').press('ArrowRight')
    assert page.input_value('#ph-brightness')=='1'
    page.click('#photoReset')
    page.evaluate("""() => {
        const dt = new DataTransfer();
        dt.items.add(new File(['invalid'], 'broken.jpg', {type:'image/jpeg'}));
        document.getElementById('photoStage').dispatchEvent(new DragEvent('drop', {dataTransfer:dt, bubbles:true}));
    }""")
    page.wait_for_selector('#photoStatus[data-error=true]')
    assert page.is_visible('#photoCanvas')
    page.click('#photoMore')
    assert '%' in page.inner_text('#photoFit')
    page.click('#photoFit')
    page.click('#photoCrop')
    assert page.inner_text('#photoSize')=='1488 × 496 px'
    page.keyboard.press('Control+z')
    assert page.inner_text('#photoSize')=='1600 × 496 px'
    page.click('#photoRedo')
    page.click('#photoRotate')
    assert page.inner_text('#photoSize')=='496 × 1488 px'
    page.click('#photoCompare')
    assert page.inner_text('#photoSize')=='1600 × 496 px'
    page.click('#photoCompare')
    page.click('#photoReset')
    page.click('#photoFlip')
    with page.expect_download() as dl:
        page.keyboard.press('Control+s')
    out=folder/(role+'.png')
    dl.value.save_as(out)
    with Image.open(out) as downloaded:
        assert downloaded.size==(1600,496)
        assert downloaded.getpixel((1550,25))[:3]==(252,189,21)
    assert not saves and before==page.evaluate('canvaCanvas.size()')
    page.click('#photoLayer')
    page.wait_for_function("canvaCanvas.getObjects().some(o=>o.name==='Label-edited.png')")
    assert page.is_visible('#viewDesignStudio') and page.evaluate('canvaCanvas.size()')==before+1
    enter()
    assert page.is_visible('#photoCanvas')
    page.set_input_files('#photoFile',dict(name='broken.png',mimeType='image/png',buffer=b'bad'))
    page.wait_for_selector('#photoStatus[data-error=true]')
    assert page.is_visible('#photoCanvas')
    page.evaluate("activeProjectId=window.activeProjectId='saved-old'")
    page.click('#photoOcr')
    page.wait_for_function("canvaCanvas.getObjects().some(o=>o.isOcrHotspot)")
    assert len(jobs)==1 and page.is_visible('#viewDesignStudio')
    assert page.evaluate("activeProjectId===null && window.activeProjectId===null")
    page.set_viewport_size(dict(width=390,height=844))
    enter()
    page.wait_for_function("document.querySelector('#mainAppSidebar').classList.contains('collapsed')")
    assert page.is_visible('#photoOpen') and page.is_visible('#photoCanvas')
    assert page.evaluate("document.getElementById('viewPhotoStudio').scrollWidth <= document.getElementById('viewPhotoStudio').clientWidth+1")
    assert not errors, errors
    print(role,'Photo Studio OK',flush=True)
    page.close()


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.getenv('CHROMIUM'))
        for role in ('admin','customer'):
            run(browser,role,Path(folder))
        browser.close()
