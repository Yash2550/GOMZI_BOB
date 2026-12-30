"""Run from the repo root with Playwright, Jinja2 and local Fabric 5 (FABRIC_JS)."""
import os
from pathlib import Path

from jinja2 import Environment, FileSystemLoader
from playwright.sync_api import sync_playwright


def exercise(browser, role):
    page = browser.new_page()
    errors = []
    page.set_default_timeout(30000)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("dialog", lambda d: d.accept())
    html = Environment(loader=FileSystemLoader("templates")).get_template("index.html").render(
        current_user=dict(full_name="Test", role=role.upper()), workspace_mode=role, csrf_token=lambda: "test")
    fabric_js = Path(os.getenv("FABRIC_JS", "static/js/vendor/fabric-5.3.0.min.js"))
    assert fabric_js.exists(), "Set FABRIC_JS to a local Fabric 5 browser build"

    def serve(route):
        url = route.request.url.split("?")[0]
        path = url.removeprefix("http://localhost/")
        if url == "http://localhost/":
            return route.fulfill(body=html, content_type="text/html")
        if url.endswith("fabric.min.js") or path.startswith("static/js/vendor/fabric-"):
            return route.fulfill(path=fabric_js)
        if path.startswith("static/js/") and Path(path).is_file():
            return route.fulfill(path=path)
        if "logo" in path.lower():
            return route.fulfill(content_type="image/gif", body=bytes.fromhex(
                "47494638396101000100800000000000ffffff2c000000000100010000020144003b"))
        return route.fulfill(status=404, json={})

    page.route("**/*", serve)
    page.goto("http://localhost/", wait_until="domcontentloaded")
    page.wait_for_function("typeof canvaCanvas !== 'undefined' && !!canvaCanvas && !!window.gomziProV2")
    js = page.evaluate
    js("""() => {
      const c = canvaCanvas;
      window.art = () => c.getObjects().find(o => o.assetType === 'full_label_artwork');
      window.names = () => c.getObjects().map(o => o.name);
      window.addBox = (name, type='sticker') => {
        const o = new fabric.Rect({name, assetType:type, width:9, height:6, left:28, top:31});
        c.add(o); return o;
      };
      window.erase = target => {
        gomziProV2.setActiveTool('eraser');
        c.fire('mouse:down', {target, e:new MouseEvent('mousedown')});
        gomziProV2.setActiveTool('pick');
      };
      window.testUpload = () => {
        const el = document.createElement('canvas'); el.width=1600; el.height=496;
        el.getContext('2d').fillRect(0,0,1600,496);
        return new Promise(resolve => openImageAsFullLabel(el.toDataURL(), 'test.png',
          {skipConfirm:true, onLoaded:()=>resolve(true)}));
      };
      return testUpload();
    }""")
    result = {}
    result["no_auto_selection"] = js("!canvaCanvas.getActiveObject()")
    actions = {
        "Delete": "document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'Delete',bubbles:true,cancelable:true}))",
        "Backspace": "document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'Backspace',bubbles:true,cancelable:true}))",
        "eraser": "erase(art())",
        "toolbar": "document.getElementById('canvaDeleteBtn').click()",
        "layer": "document.querySelector('#canvaLayersListContainer > div:last-child .layer-del').click()",
        "menu": "gomziProV2.executeCommand('delete')",
        "cut": "gomziProV2.executeCommand('cut')",
    }
    for name, action in actions.items():
        js("testUpload()")
        js("""() => {
          addBox('Repair Patch', 'local_repair_patch');
          canvaCanvas.setActiveObject(art()); refreshLayersList();
          window.originalIndex=historyIndex;
        }""")
        js(action)
        result[name] = js("!!art() && names().includes('Repair Patch') && historyIndex===originalIndex")
    js("testUpload()")
    js("() => {addBox('first');addBox('second');document.activeElement.blur()}")
    for key, expected in [('Control+z', ['first']), ('Control+y', ['first','second']),
                          ('Meta+z', ['first']), ('Control+Shift+z', ['first','second'])]:
        page.keyboard.press(key)
        page.wait_for_function("!isHistoryLocked")
        result[key] = js("names().slice(1)") == expected and js("!!art()")
    result["restored_flag"] = js("art()?.isLockedArtwork === true")
    result["mixed_selection"] = js("""() => {
      const c = canvaCanvas;
      const start = historyIndex;
      c.setActiveObject(new fabric.ActiveSelection(c.getObjects(), {canvas:c}));
      gomziProV2.executeCommand('delete');
      return !!art() && c.size()===1 && historyIndex === start+1;
    }""")
    page.keyboard.press("Control+z")
    page.wait_for_function("!isHistoryLocked")
    result["single_undo_restores_both"] = js("!!art() && names().slice(1).join() === 'first,second'")
    result["legacy_label"] = js("""() => {
      const c=canvaCanvas, source=art(), start=historyIndex;
      delete source.isLockedArtwork;
      c.setActiveObject(source);
      deleteSelectedCanvasObjects();
      erase(source);
      gomziProV2.executeCommand('select_all');
      return !!art() && !c.getActiveObjects().includes(source) && historyIndex===start;
    }""")
    result["group_protection"] = js("""() => {
      const nested = new fabric.Group([new fabric.Rect({assetType:'original_artwork_base'})]);
      const c=canvaCanvas;
      c.discardActiveObject();
      c.add(nested);
      c.setActiveObject(nested);
      deleteSelectedCanvasObjects();
      return c.contains(nested);
    }""")
    js("testUpload()")
    js("() => {canvaCanvas.setActiveObject(addBox('normal'));window.at=historyIndex}")
    page.focus("#canvaDocTitleInput")
    page.keyboard.press("Backspace")
    page.keyboard.press("Control+z")
    result["typing"] = js("historyIndex === at && names().includes('normal')")
    js("document.activeElement.blur()")
    result["key_repeat"] = js("""() => {
      document.body.dispatchEvent(new KeyboardEvent('keydown',
        {key:'z',ctrlKey:true,repeat:true,bubbles:true,cancelable:true}));
      return historyIndex===at;
    }""")
    page.keyboard.press("Delete")
    result["ordinary_delete"] = js("!!art() && names().length===1 && historyIndex===at+1")
    page.keyboard.press("Control+z")
    page.wait_for_function("!isHistoryLocked")
    result["ordinary_undo"] = js("!!art() && names().includes('normal')")
    result["ordinary_eraser"] = js("""() => {
      const prev=historyIndex; erase(canvaCanvas.getObjects()[1]);
      return !!art() && names().length===1 && historyIndex===prev+1;
    }""")
    result["duplicate_snapshot"] = js("""() => {
      const prev=historyIndex; pushCanvasHistory(); return historyIndex===prev;
    }""")
    result["busy_undo"] = js("""() => {
      const prev=historyIndex;
      undoCanvas(); undoCanvas();
      return historyIndex===prev-1;
    }""")
    page.wait_for_function("!isHistoryLocked")
    result["loaded_objects"] = js("!!art() && names().includes('normal')")
    assert not errors, errors
    print(role, js("fabric.version"), result, errors[:3], flush=True)
    assert all(result.values()), [name for name, passed in result.items() if not passed]
    page.close()


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
        for role in ("customer", "admin"):
            exercise(browser, role)
        browser.close()
