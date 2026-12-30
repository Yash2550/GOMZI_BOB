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
