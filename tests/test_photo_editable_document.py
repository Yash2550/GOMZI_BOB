import base64
import io
import fitz
import pytest
from PIL import Image, ImageChops
from services.photo_editable_document import hydrate_pdf

def decode(url):
    return Image.open(io.BytesIO(base64.b64decode(url.split(',',1)[1])))

def test_hydration_preserves_pixels_and_separates_text():
    with fitz.open() as doc:
        page=doc.new_page(width=360,height=120)
        page.draw_rect(page.rect,fill=(.94,.7,.4),color=None)
        page.insert_text((24,50),"WHEY",fontsize=30,color=(.4,.1,0))
        page.insert_text((24,89),"Nutrition",fontsize=15,color=(0,0,0))
        data=doc.tobytes()
        px=page.get_pixmap(matrix=fitz.Matrix(300/72,300/72),alpha=False)
        expected=Image.frombytes("RGB",(px.width,px.height),px.samples)
    hydrated=hydrate_pdf(data)
    assert hydrated["width"]==1500 and hydrated["height"]==500
    assert {l["text"]["str"] for l in hydrated["layers"]}=={"WHEY","Nutrition"}
    result=decode(hydrated["background"]).convert("RGBA")
    assert ImageChops.difference(result.convert("RGB"),expected).getbbox()
    for layer in hydrated["layers"]:
        result.alpha_composite(decode(layer["png"]).convert("RGBA"),(layer["x"],layer["y"]))
    assert ImageChops.difference(result.convert("RGB"),expected).getbbox() is None
    assert hydrated["unassignedChangedPixels"]==0

@pytest.mark.parametrize("data,dpi",[(b"invalid",300),(b"%PDF-invalid",72)])
def test_reject_invalid(data,dpi):
    with pytest.raises(ValueError):
        hydrate_pdf(data,dpi)

def test_selected_page_and_source_vectors():
    with fitz.open() as doc:
        doc.new_page(width=100,height=50)
        page=doc.new_page(width=240,height=80)
        page.draw_rect(page.rect,fill=(.2,.4,.6),color=None)
        page.insert_text((16,35),"Second page",fontsize=15)
        data=doc.tobytes()
    result=hydrate_pdf(data,150,page_index=1,include_vectors=True)
    assert result["page_index"]==1 and result["pages"]==2
    assert result["layers"][0]["text"]["str"]=="Second page"
    assert "<path" in result["vector_svg"] and "Second page" not in result["vector_svg"]
    with pytest.raises(ValueError):
        hydrate_pdf(data,page_index=2)


def test_chunked_hydration_preserves_every_layer_and_pixel(monkeypatch):
    import services.photo_editable_document as service
    with fitz.open() as doc:
        p=doc.new_page(width=390,height=140)
        p.draw_rect(p.rect,fill=(.9,.7,.2),color=None)
        p.insert_text((8,55),"Large letter span",fontsize=40,color=(.3,.1,0))
        p.insert_text((8,100),"Second line",fontsize=20)
        data=doc.tobytes()
    expected=service.hydrate_pdf(data,300,include_vectors=True)
    monkeypatch.setattr(service,"WORK_PIXELS",121)
    actual=service.hydrate_pdf(data,300,include_vectors=True)
    assert actual==expected
