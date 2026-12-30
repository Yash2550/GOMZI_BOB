"""Run from repo root with Playwright Chromium, Jinja2 and Pillow. Backend calls are stubbed."""
from playwright.sync_api import sync_playwright
from jinja2 import Environment, FileSystemLoader
from PIL import Image
from pathlib import Path
import io
import os
html=Environment(loader=FileSystemLoader('templates')).get_template('index.html').render(current_user=dict(name='Test',email='test@example.com'),workspace_mode='customer',csrf_token=lambda:'test')
with sync_playwright() as p:
 b=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH'),args=['--no-sandbox'])
 page=b.new_page()
 errors=[]
 page.on('pageerror',lambda error: errors.append(str(error)))
 page.on('dialog',lambda d:d.accept())
 def route(r):
  url=r.request.url.split('?')[0]
  path=url.replace('http://localhost/','')
  if url=='http://localhost/':r.fulfill(body=html,content_type='text/html')
  elif path.startswith('static/js/'):r.fulfill(path=path)
  else:r.fulfill(status=404,json={})
 page.route('**/*',route)
 page.set_default_timeout(30000)
 page.goto('http://localhost/')
 print(page.evaluate('[typeof canvaCanvas, typeof document.querySelector("#inputUploadFullLabel").onchange]'))
 for w,h in [(1600,496),(640,320),(1919,600),(1920,600),(3840,1200)]:
  buf=io.BytesIO()
  Image.new("RGB",(w,h),"green").save(buf,"PNG")
  page.set_input_files("#inputUploadFullLabel",dict(name=f"{w}.png",mimeType="image/png",buffer=buf.getvalue()))
  page.wait_for_function("""([w,h])=>canvaCanvas._originalSourceSize?.width===w && canvaCanvas._originalSourceSize.height===h && canvaCanvas.getObjects().some(o=>o.assetType==='full_label_artwork'&&o.width===w&&o.height===h)""",arg=[w,h])
  print(w,h,'OK')
 page.wait_for_timeout(500)
 assert not errors, errors
 page.close()
 b.close()
