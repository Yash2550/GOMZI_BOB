"""Run from the repository root. Uses a real Fabric canvas and mocked unrelated APIs."""
import os
import base64
import tempfile
from pathlib import Path

from jinja2 import Environment, FileSystemLoader
from playwright.sync_api import sync_playwright
from psd_tools import PSDImage


def check(browser, role, folder):
    page = browser.new_page(accept_downloads=True)
    html = Environment(loader=FileSystemLoader("templates")).get_template("index.html").render(
        current_user=dict(full_name="Test", role=role.upper()), workspace_mode=role, csrf_token=lambda: "test")
    page.set_default_timeout(30000)
    errors, calls = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("dialog", lambda d: d.accept())

    actions = []
    mock_layer = dict(id=9, depth=0, name="<b>Product</b>", kind="text", visible=True, text="Whey", opacity=100, locked=False)
    def route(r):
        url = r.request.url.split("?")[0]
        path = url.removeprefix("http://localhost/")
        if "logo" in path.lower() and not path.endswith(".js"):
            return r.fulfill(body=bytes.fromhex("47494638396101000100800000000000ffffff2c000000000100010000020144003b"), content_type="image/gif")
        if url == "http://localhost/":
            return r.fulfill(body=html, content_type="text/html")
        if path.startswith(("static/js/", "static/css/")) and Path(path).is_file():
            return r.fulfill(path=path)
        if path.startswith("api/photoshop/"):
            if path == "api/photoshop/studio":
                data = r.request.post_data_json
                action = data["action"]
                actions.append(action)
                if action in ("visible", "text", "opacity"):
                    mock_layer[action] = data["value"]
                return r.fulfill(json=dict(key="a" * 32, name="work.psb", saved=action in ("save", "start"),
                    width=4096, height=2048, layers=[mock_layer],
                    preview="data:image/png;base64," + base64.b64encode((folder / "return.png").read_bytes()).decode("ascii")))
            calls.append(path)
            return r.fulfill(json={"available": True, "picker_requested": True})
        return r.fulfill(status=404, json={})

    page.route("**/*", route)
    page.goto("http://localhost/", wait_until="domcontentloaded")
    page.wait_for_function("typeof canvaCanvas !== 'undefined' && !!canvaCanvas")
    page.evaluate("""() => {
        const c = canvaCanvas;
        c.clear();
        c._logicalWidth = 400;
        c._logicalHeight = 200;
        c.backgroundColor = '#ffffff';
        c.add(new fabric.Rect({left:0,top:0,width:220,height:120,fill:'red',name:'Red'}));
        c.add(new fabric.Rect({left:120,top:50,width:220,height:130,fill:'blue',name:'Blue'}));
        c.add(new fabric.Rect({left:0,top:0,width:400,height:200,fill:'black',isOcrHotspot:true}));
        c.setViewportTransform([2,0,0,2,-310,-60]);
        document.getElementById('psExportMenu').click();
    }""")
    if role == "admin":
        page.click("#psChoose")
        page.wait_for_function("document.getElementById('psStatus').textContent.includes('Windows dialog')")
        assert calls == ["api/photoshop/status", "api/photoshop/open"]
    else:
        assert page.is_hidden("#psChoose") and page.is_hidden("#psStart") and not calls

    with page.expect_download() as dl:
        page.click("#psSave")
    output = folder / (role + ".psd")
    dl.value.save_as(output)
    psd = PSDImage.open(output)
    assert psd.size == (400, 200)
    assert [l.name for l in psd] == ["Studio background", "Red", "Blue"]
    for pic in [psd.topil(), psd.composite(force=True)]:
        assert pic.getpixel((60, 60))[:3] == (255, 0, 0)
        assert pic.getpixel((140, 80))[:3] == (0, 0, 255)
        assert pic.getpixel((380, 190))[:3] == (255, 255, 255)
    assert page.evaluate("canvaCanvas.viewportTransform") == [2, 0, 0, 2, -310, -60]
    original = page.evaluate("canvaCanvas.getObjects().length")
    for file, message in [(folder / "bad.psd", "Incomplete"), (folder / "large.psb", "64 MiB")]:
        page.set_input_files("#psFile", file)
        page.wait_for_function("s => document.getElementById('psStatus').textContent.includes(s)", arg=message)
        assert page.evaluate("canvaCanvas.getObjects().length") == original
    page.set_input_files("#psFile", output)
    page.wait_for_function("!document.getElementById('psDialog').open")
    assert page.evaluate("canvaCanvas.getObjects().length") == original + 1
    assert page.evaluate("canvaCanvas.getActiveObject().getSrc().startsWith('data:image/png')")
    page.evaluate("document.getElementById('psImportMenu').click()")
    page.set_input_files("#psFile", folder / "small.psb")
    page.wait_for_function("!document.getElementById('psDialog').open")
    assert page.evaluate("canvaCanvas.getObjects().length") == original + 2
    page.evaluate("document.getElementById('psImportMenu').click()")
    page.check("#psSeparate")
    before = page.evaluate("historyIndex")
    page.set_input_files("#psFile", output)
    page.wait_for_function("!document.getElementById('psDialog').open")
    assert page.evaluate("canvaCanvas.getObjects().length") == original + 5
    assert page.evaluate("historyIndex") == before + 1
    assert page.evaluate("canvaCanvas.getActiveObject().name") == "Photoshop layer 3"
    page.evaluate("undoCanvas()")
    page.wait_for_function("n => !isHistoryLocked && canvaCanvas.getObjects().length === n", arg=original + 2)
    page.evaluate("document.getElementById('psImportMenu').click()")
    page.set_input_files("#psFile", folder / "return.png")
    page.wait_for_function("!document.getElementById('psDialog').open")
    assert page.evaluate("canvaCanvas.getObjects().length") == original + 3
    if role == "admin":
        page.evaluate("document.getElementById('psImportMenu').click()")
        page.click("#psStart")
        page.wait_for_selector("#psWords")
        assert page.input_value("#psWords") == "Whey"
        assert page.locator("#psLayers b").count() == 0
        page.fill("#psWords", "Whey | ચોકલેટ")
        page.click("#psApplyText")
        page.wait_for_function("!document.getElementById('psApplyText').disabled")
        assert page.input_value("#psWords") == "Whey | ચોકલેટ"
        page.locator("#psOpacity").press("ArrowLeft")
        page.wait_for_function("document.getElementById('psPercent').textContent === '99%'")
        page.click("#psLayers input")
        page.click("#psUndo")
        page.click("#psWrite")
        page.wait_for_function("document.getElementById('psNotice').textContent.includes('saved on this PC')")
        page.click("#psToStudio")
        page.wait_for_function("!document.getElementById('psWorkspace').open")
        assert page.evaluate("canvaCanvas.getObjects().length") == original + 4
        assert actions == ["start", "text", "opacity", "visible", "undo", "save"], actions
    assert not [e for e in errors if 'photoshop' in e.lower()], errors
    print(role, 'passed. Page errors with unrelated services mocked:', errors[:3])
    page.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        folder = Path(tmp)
        (folder / "bad.psd").write_bytes(b"broken")
        with (folder / "large.psb").open("wb") as f:
            f.truncate(65 * 1024 * 1024)
        psb = PSDImage.new("RGB", (200, 100), color=(31, 90, 120))
        psb.topil().save(folder / "return.png")
        psb._record.header.version = 2
        psb.save(folder / "small.psb")
        browser = p.chromium.launch(executable_path=os.getenv("CHROMIUM"))
        for role in ["customer", "admin"]:
            check(browser, role, folder)
        browser.close()
