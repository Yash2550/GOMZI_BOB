import io
import zipfile

import fitz
import pytest
from PIL import Image
from services.photo_document_preview import render_photo_document


def pdf_source():
    with fitz.open() as d:
        p=d.new_page(width=720,height=240)
        p.insert_text((30,60),"Editable source",fontsize=20)
        return d.tobytes()


@pytest.mark.parametrize("ext",["pdf","ai"])
def test_pdf_source_render(ext):
    png,dpi,mode,pages=render_photo_document(pdf_source(),"label."+ext)
    assert (dpi,mode,pages)==(300,"pdf-render",1)
    im=Image.open(io.BytesIO(png))
    assert im.size==(3000,1000)
    assert abs(im.info["dpi"][0]-300)<1


def test_cdr_preview_and_invalid_variant():
    src=io.BytesIO(); Image.new("RGB",(192,64),"red").save(src,format="PNG")
    container=io.BytesIO()
    with zipfile.ZipFile(container,"w") as z:
        z.writestr("previews/page1.png",src.getvalue())
    png,dpi,mode,pages=render_photo_document(container.getvalue(),"label.cdr")
    assert (dpi,mode,pages)==(0,"cdr-preview",0)
    assert Image.open(io.BytesIO(png)).getpixel((0,0))==(255,0,0,255)
    with pytest.raises(ValueError):
        render_photo_document(b"RIFF0000CDR","label.cdr")
    with pytest.raises(ValueError):
        render_photo_document(b"not pdf","label.pdf")


def test_bounded_pdf():
    with fitz.open() as d:
        d.new_page(width=10000,height=10000)
        png,dpi,mode,pages=render_photo_document(d.tobytes(),"large.pdf",600)
    im=Image.open(io.BytesIO(png))
    assert im.width*im.height<=16_000_000 and max(im.size)<=8192 and dpi<600
