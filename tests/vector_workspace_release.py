"""Check the exact served template/asset contract; no Flask/browser required."""
from html.parser import HTMLParser
from pathlib import Path
import json
import re

ROOT=Path(__file__).resolve().parents[1]
class Markup(HTMLParser):
    def __init__(self):
        super().__init__()
        self.nodes=[]
    def handle_starttag(self,tag,attrs):
        self.nodes.append((tag,dict(attrs)))

p=Markup()
p.feed((ROOT/'templates/index.html').read_text())
nodes=p.nodes
def attrs(**expected):
    return [a for _,a in nodes if all(a.get(k)==v for k,v in expected.items())]
by_id={a['id']:a for _,a in nodes if 'id' in a}
assert 'active' in by_id['drawerVector']['class'].split()
assert 'active' not in by_id['drawerAiTools']['class'].split()
assert len(attrs(**{'data-drawer':'vector'}))==1
assert 'collapsed' in by_id['studioLeftPanel']['class'].split()
assert 'hidden' in by_id['canvaLiveJarPanel']
assert 'hidden' not in by_id['vectorObjectsDock']
release=json.loads((ROOT/'static/studio-release.json').read_text())
assert release['release']=='vector-7.4.1' and release['default_drawer']=='collapsed'
for script in release['required_modules']:
    assert (ROOT/'static/js'/script).is_file()
    assert attrs(src='/static/js/'+script+'?v=vector-7.4.1'), script
script=(ROOT/'static/js/studio_pro_v2.js').read_text()
core=(ROOT/'static/js/studio_core.js').read_text()
all_commands={a.get('data-pro-cmd') for _,a in nodes}
vector_commands={c for c in all_commands if c and c.startswith('vec_')}
assert len(vector_commands)==21
buttons=[a for _,a in nodes if 'vector-action' in a.get('class','').split()]
assert len(buttons)>=30
for button in buttons:
    cmd=button['data-pro-cmd']
    if cmd.startswith('draw_'):
        assert attrs(**{'data-pro-tool':cmd[5:]}), cmd
    else:
        assert re.search(r"case\s+['\"]"+re.escape(cmd)+r"['\"]",script),cmd
for cmd in ('open_file','open_ai_drawer','open_photo_workspace','open_vector_drawer','new_doc'):
    assert cmd in all_commands
assert 'closeStudioDrawer()' in core and "switchVectorDock('objects')" in core
assert "switchMainView('photo-studio')" in script
assert "strokeWidth: 0," in script
assert "Design Studio V7" in script
ribbon_tabs=attrs(role='tab')
for key in ('create','shape','text','arrange','ai'):
    tab=by_id['vectorRibbonTab-'+key];panel=by_id['vectorRibbon-'+key]
    assert tab['aria-controls']==panel['id']
    assert ('hidden' in panel)==(key!='create')
ribbon=[a for _,a in nodes if 'vector-ribbon-tool' in a.get('class','').split()]
assert len(ribbon)>=30
for button in ribbon:
    cmd=button['data-pro-cmd']
    if cmd.startswith('draw_'):
        assert attrs(**{'data-pro-tool':cmd[5:]}),cmd
    else:
        assert re.search(r"case\s+['\"]"+re.escape(cmd)+r"['\"]",script),cmd
assert 'bindVectorRibbon();' in script
assert by_id['vectorFocusBtn']['data-pro-cmd']=='focus_canvas'
assert 'vectorAlignReference' in by_id
for mode in ('left','right','center','top','middle','bottom'):
    assert attrs(**{'data-pro-cmd':'align_'+mode})
assert release['default_port']==5050
assert 'nativeSvgReviewDialog' in by_id
assert 'studioThemeToggle' in by_id
assert 'gomzi-lucide-icons.js' in (ROOT/'templates/index.html').read_text()
assert 'return openNativeVectorFile(file)' in core
assert 'compareAppearance(staged)' in core
assert 'PORT=5050' in (ROOT/'Start-Vector-Studio.cmd').read_text()
assert release['default_ocr_overlay'] is False
assert 'let _showOcrBoxOverlays = false' in core
assert 'window.GomziVectorWorkspace.nearestSnap' in core
assert 'editStudioTextTarget(target)' in core and 'editStudioTextTarget(target)' in script

assert 'switchVectorDock(p.hidden' in core
print(f"PASS: canvas-first layout, {len(ribbon)} ribbon commands, independent 3D dock. ")
print(f"PASS: Vector default drawer, release manifest, module cache versions, {len(buttons)} visible wired tool controls, Photo/AI routes.")
