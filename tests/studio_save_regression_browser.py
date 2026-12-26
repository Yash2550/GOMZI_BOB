"""Verify actual browser save behavior at the bounded undo cap and copy reload."""
import os
from pathlib import Path
from copy import deepcopy
from jinja2 import Environment, FileSystemLoader
from playwright.sync_api import sync_playwright

def run(browser, role):
    page = browser.new_page()
    page.set_default_timeout(20000)
    errors, held, saves, loads = [], [], [], []
    page.on('pageerror', lambda error: errors.append(str(error)))
    html = Environment(loader=FileSystemLoader('templates')).get_template('index.html').render(
        current_user=dict(full_name='Gomzi', role=role.upper()), workspace_mode=role, csrf_token=lambda: 'test')
    projects = {'old': dict(id='old', title='Original project', canvas_json=dict(width=320, height=160,
        objects=[dict(type='rect', name='Original', left=5, top=5, width=16, height=16, fill='#111111')]))}
    hold = True

    def fulfill_save(route, payload):
        pid = payload.get('id') or 'new'
        projects[pid] = dict(id=pid, title=payload['title'], canvas_json=payload['canvas_json'])
        route.fulfill(json=dict(success=True, ok=True, project=dict(id=pid)))

    def serve(route):
        nonlocal hold
        path = route.request.url.split('?')[0].removeprefix('http://localhost/')
        method = route.request.method
        if not path or path == 'design-studio':
            return route.fulfill(body=html, content_type='text/html')
        if path.startswith(('static/js/', 'static/css/')) and Path(path).is_file():
            return route.fulfill(path=path)
        if method == 'GET' and path in ('api/projects/old', 'api/projects/new', 'api/customer/projects/old', 'api/customer/projects/new'):
            pid = path.rsplit('/',1)[1]
            loads.append(pid)
            return route.fulfill(json=dict(project=projects[pid]))
        if method in ('POST', 'PUT') and path in ('api/projects', 'api/customer/projects', 'api/customer/projects/old', 'api/customer/projects/new'):
            payload = route.request.post_data_json
            saves.append(deepcopy(payload))
            if hold:
                hold = False
                held.append((route,payload))
                return
            return fulfill_save(route,payload)
        return route.fulfill(status=404,json={})

    page.route('**/*', serve)
    page.goto('http://localhost/design-studio?project_id=old')
    page.wait_for_function("activeProjectId==='old' && !isHistoryLocked && canvaCanvas.getObjects().some(o=>o.name==='Original')")
    page.evaluate("""() => {
        for(let i=0;i<43;i++) canvaCanvas.add(new fabric.Rect({name:'Edit '+i, left:i, width:3,height:3}));
    }""")
    assert page.evaluate("historyIndex===39 && canvasHistory.length===40")
    with page.expect_request(lambda r: r.method in ('POST','PUT') and '/api/' in r.url and 'projects' in r.url):
        page.evaluate("() => {window.pendingSave=saveCurrentProject();}")
    # The network request is deliberately retained by the route until we make an edit.
    for _ in range(20):
        if held: break
        page.wait_for_timeout(50)
    assert held
    page.evaluate("() => {canvaCanvas.add(new fabric.Rect({name:'Late edit',left:70,width:4,height:4}));}")
    assert page.evaluate("historyIndex===39")
    route,payload=held.pop()
    assert not any(o.get('name')=='Late edit' for o in payload['canvas_json']['objects'])
    fulfill_save(route,payload)
    assert page.evaluate("window.pendingSave") is True
    assert page.locator('#topSaveStatusText').inner_text()=='Unsaved edits'
    assert page.evaluate("saveCurrentProject()") is True
    assert page.locator('#topSaveStatusText').inner_text().startswith('Saved')
    assert any(o.get('name')=='Late edit' for o in projects['old']['canvas_json']['objects'])
    original = deepcopy(projects['old'])
    assert page.evaluate("saveCurrentProject({copyTitle:'New copy'})") is True
    assert page.evaluate("activeProjectId==='new' && window.INITIAL_PROJECT_ID==='new' && new URL(location.href).searchParams.get('project_id')==='new'")
    assert saves[-1]['id'] is None
    page.reload()
    page.wait_for_function("activeProjectId==='new' && !isHistoryLocked && canvaCanvas.getObjects().some(o=>o.name==='Late edit')")
    assert loads[-1]=='new'
    page.evaluate("() => {canvaCanvas.add(new fabric.Rect({name:'Copy only',width:4,height:4}));}")
    assert page.evaluate("saveCurrentProject()") is True
    assert projects['old']==original
    assert saves[-1]['id']=='new'
    assert any(o.get('name')=='Copy only' for o in projects['new']['canvas_json']['objects'])
    assert not errors, errors
    print(role, 'bounded history late edit and copy reload preserve original: PASS',flush=True)
    page.close()

if __name__=='__main__':
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.getenv('CHROMIUM'))
        for role in ('admin','customer'):
            run(browser,role)
        browser.close()
