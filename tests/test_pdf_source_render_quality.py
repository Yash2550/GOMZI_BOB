"""Source PDF render must render real vectors at bounded print resolution."""
import base64
import io

import fitz
from PIL import Image
from reconstruction_engine.smart_importer import import_native_pdf_or_ai


def test_pdf_source_render_300ppi():
    with fitz.open() as doc:
        page=doc.new_page(width=432,height=144)
        page.insert_text((20,50),'GOMZI 100% SOURCE',fontsize=18)
        page.draw_line((10,90),(420,90),color=(0,0,0),width=.25)
        raw=doc.tobytes()
    result=import_native_pdf_or_ai(raw)
    info=result['source_render']
    assert info == {'width':1800,'height':600,'dpi':300.0,'requested_dpi':300,'capped':False}
    image=Image.open(io.BytesIO(base64.b64decode(result['preview_url'].split(',')[1])))
    assert image.size==(1800,600)
    assert abs(image.info['dpi'][0]-300)<.1
    assert result['native_vector_mode'] and result['stats']['text_objects']>0


def test_large_pdf_render_is_bounded_and_reports_effective_ppi():
    with fitz.open() as doc:
        page=doc.new_page(width=1440,height=1440)
        page.draw_rect(fitz.Rect(5,5,1435,1435),color=(0,0,0))
        raw=doc.tobytes()
    info=import_native_pdf_or_ai(raw)['source_render']
    assert info['capped'] and 0<info['dpi']<300
    assert max(info['width'],info['height'])<=4096
    assert info['width']*info['height']<=16_000_000
