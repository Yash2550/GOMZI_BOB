"""Live Flask + Chromium smoke test; external network is blocked, no API stubs.
Set PHOTO_PSD and PHOTO_PDF to optional user fixtures; no private files committed.
"""
import io
import hashlib
import os
import tempfile
import threading
from pathlib import Path

import fitz
from PIL import Image
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server
from psd_tools import PSDImage

def main():
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["DATABASE_URL"]="sqlite:///"+tmp+"/test.db"
        os.environ["SECRET_KEY"]="test-only-photo-recovery-session"
        os.environ["WERKZEUG_RUN_MAIN"]="false"
        os.environ["CDR_TEMPLATE_DIR"]=tmp
        from app import app
        from models import User
        server=make_server("127.0.0.1",0,app,threaded=True)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        url=f"http://127.0.0.1:{server.server_port}"
        try:
            with sync_playwright() as p:
                browser=p.chromium.launch(executable_path=os.getenv("CHROMIUM"))
                for role in ("SUPER_ADMIN","CUSTOMER"):
                    page=browser.new_page(viewport={"width":1920,"height":1080},accept_downloads=True)
                    page.route("**/*",lambda route:route.continue_() if route.request.url.startswith(url+"/") else route.abort())
                    errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    # Build a real signed test session for the isolated seeded DB.
                    # Match Flask-Login's strong session protection (client IP and UA).
                    with app.app_context():
                        uid=User.query.filter_by(role=role).first().id
                    ua=page.evaluate("navigator.userAgent").encode()
                    ident=hashlib.sha512(f"{b'127.0.0.1'}|{ua}".encode()).hexdigest()
                    cookie=app.session_interface.get_signing_serializer(app).dumps(
                        {"_user_id":str(uid),"_fresh":True,"_id":ident})
                    page.context.add_cookies([{"name":app.config["SESSION_COOKIE_NAME"],"value":cookie,"url":url}])
                    page.goto(url+"/design-studio#photo-studio",wait_until="domcontentloaded")
                    page.wait_for_function("!document.getElementById('photoNativeOpen').disabled",timeout=30000)
                    assert page.locator("#photoNativeFrame").is_visible()
                    assert page.locator("#gomziPhotoStudioView").count()==0
                    frame=page.frame_locator("#photoNativeFrame")
                    png=io.BytesIO();Image.new("RGB",(192,64),"#bd6928").save(png,format="PNG")
                    with page.expect_file_chooser() as fc:
                        page.click("#photoNativeOpen")
                    fc.value.set_files({"name":"test.png","mimeType":"image/png","buffer":png.getvalue()})
                    page.wait_for_function("document.getElementById('photoNativeStatus').textContent.includes('192 × 64')")
                    assert frame.locator("#homew").is_hidden()
                    page.click("#photoNativeSave")
                    page.wait_for_function("!document.getElementById('photoNativeProject').disabled")
                    with page.expect_download() as dl:
                        page.click("#photoNativeProject")
                    assert dl.value.suggested_filename.endswith(".gomzi")
                    # Actual PDF endpoint, without stubbing.
                    with fitz.open() as doc:
                        doc.new_page(width=720,height=240).insert_text((40,60),"Source label")
                        pdf=doc.tobytes()
                    payload={"name":"source.pdf","mimeType":"application/pdf","buffer":pdf}
                    if os.getenv("PHOTO_PDF"): payload=os.environ["PHOTO_PDF"]
                    with page.expect_file_chooser() as fc:
                        page.click("#photoNativeOpen")
                    fc.value.set_files(payload)
                    page.wait_for_function("document.getElementById('photoNativeStatus').textContent.includes('Source-rendered page 1')",timeout=60000)
                    if os.getenv("PHOTO_PROOF"): page.screenshot(path=str(Path(os.environ["PHOTO_PROOF"])/(role+"-pdf.png")))
                    if os.getenv("PHOTO_PSD"):
                        with page.expect_file_chooser() as fc:
                            page.click("#photoNativeOpen")
                        fc.value.set_files(os.environ["PHOTO_PSD"])
                        f=page.frame(url=lambda u:"photo_editor.html" in u)
                        f.wait_for_function("D && D.psdImport !== undefined && D.psdImport !== null")
                        ref=PSDImage.open(os.environ["PHOTO_PSD"])
                        assert f.evaluate("[D.w,D.h]")==list(ref.size)
                        print(role,"PSD fidelity",f.evaluate("D.psdImport"),flush=True)
                        if os.getenv("PHOTO_PROOF"): page.screenshot(path=str(Path(os.environ["PHOTO_PROOF"])/(role+"-psd.png")))
                    assert not errors,errors
                    print(role,"live authenticated test session, native open click, PNG, editable snapshot, PDF backend OK",flush=True)
                    page.close()
                browser.close()
        finally:
            server.shutdown()

if __name__=="__main__": main()
