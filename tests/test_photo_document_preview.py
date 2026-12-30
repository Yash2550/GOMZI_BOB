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


def test_real_pdf_render_endpoint_authenticated(monkeypatch):
    from app import app
    from models import User

    # Seed a test login session without sending or storing passwords. The
    # actual Flask endpoint, CSRF validator, RBAC and PDF service remain active.
    with app.app_context():
        user = User.query.filter_by(role="SUPER_ADMIN", status="active").first()
        assert user is not None
        user_id = str(user.id)
    monkeypatch.setattr(app.login_manager, "session_protection", None)
    client = app.test_client()
    assert any(rule.rule == "/api/photo-studio/render-document" and "POST" in rule.methods
               for rule in app.url_map.iter_rules())
    with client.session_transaction() as sess:
        sess["_user_id"] = user_id
        sess["_fresh"] = True
    token = client.get("/api/auth/csrf-token").get_json()["csrf_token"]
    with fitz.open() as doc:
        page = doc.new_page(width=240, height=80)
        page.draw_rect(page.rect, fill=(.9,.8,.7), color=None)
        page.insert_text((10,30), "GOMZI PDF", fontsize=16)
        data = doc.tobytes()
    response = client.post("/api/photo-studio/render-document",
                           data={"file": (io.BytesIO(data), "label.pdf"), "dpi": "150",
                                 "editable": "1", "vectors": "1"},
                           headers={"X-CSRFToken": token})
    assert response.status_code == 200, response.get_data(as_text=True)[:500]
    result = response.get_json()
    assert result["width"] == 500
    assert result["layers"][0]["text"]["str"] == "GOMZI PDF"
    assert "<path" in result["vector_svg"]
    assert response.headers["Cache-Control"] == "no-store"


def test_running_studio_release_health():
    from app import app
    response=app.test_client().get("/health/studio")
    assert response.status_code==200, response.get_json()
    result=response.get_json()
    assert result["ready"] and result["pdf_route"] and result["backend"]>=3
    assert response.headers["Cache-Control"]=="no-store"
