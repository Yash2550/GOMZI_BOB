"""Browser integration. Optional local fixture arguments are kept out of Git."""
import io
import json
import os
import sys
import tempfile
from pathlib import Path

from jinja2 import Environment, FileSystemLoader
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright
from psd_tools import PSDImage


def run(browser, role, folder):
    page = browser.new_page(accept_downloads=True)
    page.set_default_timeout(30000)
    errors, saves = [], []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("dialog", lambda d: d.accept("Test copy") if d.type == "prompt" else d.accept())
    html = Environment(loader=FileSystemLoader("templates")).get_template("index.html").render(
        current_user=dict(full_name="Test", role=role.upper()), workspace_mode=role, csrf_token=lambda: "test")
    width, height = 1600, 496
    buf = io.BytesIO()
    im = Image.new('RGB', (width, height), '#222222')
    ImageDraw.Draw(im).text((43, 60), '4.5', fill='white')
    im.save(buf, "PNG")
    content = buf.getvalue()
    regions = [dict(text="45", second_reading="4.5", review_reasons=["Readers disagree on a number"],
                    left=42, top=60, width=27, height=14, color="#fafafa", fontSize=10, conf=.97)]
    name = "demo.png"
    if len(sys.argv) > 2:
        p = Path(sys.argv[1])
        content = p.read_bytes()
        name = p.name
        data = json.loads(Path(sys.argv[2]).read_text())
        regions, width, height = data['text_blocks'], data['image_width'], data['image_height']

    def serve(route):
        path = route.request.url.split("?")[0].removeprefix("http://localhost/")
        if not path:
            return route.fulfill(body=html, content_type="text/html")
        if path.startswith(("static/js/", "static/css/")) and Path(path).is_file():
            return route.fulfill(path=path)
        if path == "api/canva/ocr-jobs":
            return route.fulfill(json=dict(success=True, job_id="review"))
        if path == "api/canva/ocr-jobs/review":
            return route.fulfill(json=dict(status="completed", result=dict(
                success=True, regions=regions, image_width=width, image_height=height)))
        if path in ("api/projects", "api/customer/projects") and route.request.method == 'POST':
            saves.append(route.request.post_data_json)
            return route.fulfill(json=dict(ok=True, project=dict(id="new")) if role == "customer"
                                 else dict(success=True, project=dict(id="new")))
        if path == "api/canva/repair-text-region":
            from reconstruction_engine.local_text_repair import repair_local_text_region
            args = route.request.post_data_json
            args.pop("image_data", None)
            return route.fulfill(json=repair_local_text_region(content, **args))
        return route.fulfill(status=404,json={})

    page.route("**/*", serve)
    page.goto("http://localhost/")
    page.wait_for_function("!!canvaCanvas && !!document.getElementById('lrOpen').onclick")
    page.set_input_files('#inputUploadFullLabel',dict(name=name, mimeType='image/webp' if name.endswith('.webp') else 'image/png', buffer=content))
    page.wait_for_function("canvaCanvas.getObjects().some(o=>o.isOcrHotspot)")
    page.evaluate("activeProjectId='old';document.getElementById('lrOpen').click()")
    assert page.locator('#lrLines button').count() == len(regions)
    page.click('#lrVariant')
    page.wait_for_function("activeProjectId==='new'")
    assert len(saves)==1 and saves[0]["id"] is None and saves[0]["title"]=="Test copy"
    page.evaluate("document.getElementById('lrOpen').click()")
    if len(sys.argv) > 2:
        page.fill('#lrSearch','1.5')
    else:
        assert page.input_value('#lrPrimary')=='45'
        page.click('#lrUse')
        assert page.input_value('#lrDraft')=='4.5'
        assert page.input_value('#lrPrimary')=='45'
        before = page.evaluate("getCleanCanvasDataURL(1)")
        page.click('#lrEdit')
        assert page.input_value('#quickEditTextInput') == '4.5'
        page.evaluate("document.getElementById('quickEditCancelBtn').click()")
        page.wait_for_function("!canvaCanvas.getObjects().some(o=>o.isTempInlineEdit || o.isTempInlineMask)")
        assert before == page.evaluate("getCleanCanvasDataURL(1)")
        page.evaluate("document.getElementById('lrOpen').click()")
    assert page.evaluate("document.getElementById('lrPreview').width>0")
    page.check('#lrInclude')
    value=page.input_value('#lrDraft')
    page.click('#lrMake')
    assert page.is_checked('#psTypeDrafts')
    with page.expect_download() as dl:
        page.click('#psSave')
    output=folder/(role+'-label.psd')
    dl.value.save_as(output)
    doc=PSDImage.open(output)
    types=[o for o in doc.descendants() if o.kind=="type"]
    assert len(types)==1 and not types[0].visible and types[0].text.strip()==value
    page.click('#psClose')
    page.evaluate("document.getElementById('lrOpen').click()")
    page.evaluate("canvaCanvas._activeDocId='other'")
    page.click('#lrMake')
    assert not page.is_visible('#psDialog') and not page.is_visible('#labelReview')
    assert not errors, errors
    print(role, 'review, new copy, hidden type layer passed', len(regions), flush=True)
    page.close()


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM'))
        for role in ('customer','admin'):
            run(browser,role,Path(tmp))
        browser.close()
