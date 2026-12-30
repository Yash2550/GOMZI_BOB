"""Hydrate PDF text into editable layers without changing unedited pixels.

The original rendered page remains the fidelity reference. Removing PDF text
with MuPDF reveals underlying artwork; only attributable changed pixels are
copied into the clean background. Each source-text layer contains an opaque
pixel cache of its original ink and vector-derived typography metadata.
Unsupported text and artwork remain part of the protected background.
"""
import base64
import io
import math
import hashlib
import re

import fitz
import numpy as np
from PIL import Image

from services.photo_document_preview import MAX_BYTES, MAX_PIXELS, MAX_SIDE

MAX_LAYERS = 140
MAX_RESPONSE_BYTES = 48 * 1024 * 1024
# Bound temporary NumPy work, not document dimensions or layer counts.
WORK_PIXELS = 128 * 1024


def _png(a):
    out = io.BytesIO()
    Image.fromarray(a).save(out, format="PNG")
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode("ascii")


def _family(name):
    name = re.sub(r"^[A-Z]{6}\+", "", name)
    name = re.sub(r"[-_](?:bolditalic|boldoblique|semibold|medium|regular?|italic|oblique|bold|regula|black|heavy|light)$", "", name, flags=re.I)
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name).replace("-", " ").strip() or "Arial"


def hydrate_pdf(data, dpi=300, *, page_index=0, include_vectors=False):
    if not data or len(data) > MAX_BYTES or not data.startswith(b"%PDF-"):
        raise ValueError("Choose a non-empty PDF-compatible document up to 35 MiB.")
    if dpi not in (150, 300, 450, 600):
        raise ValueError("Unsupported preview resolution.")
    with fitz.open(stream=data, filetype="pdf") as doc:
        if doc.needs_pass or not doc.page_count:
            raise ValueError("Encrypted or empty document.")
        if not isinstance(page_index, int) or not 0 <= page_index < doc.page_count:
            raise ValueError("PDF page number is outside the document.")
        page = doc[page_index]
        w, h = page.rect.width, page.rect.height
        if page.rotation or not all(math.isfinite(v) and v > 0 for v in (w, h)):
            raise ValueError("Rotated or invalid page; use source preview.")
        scale = min(dpi / 72, (MAX_SIDE-2) / max(w,h), math.sqrt((MAX_PIXELS-32000)/(w*h)))
        mat = fitz.Matrix(scale,scale)
        original = page.get_pixmap(matrix=mat, alpha=False)
        W,H = original.width,original.height
        if W*H > MAX_PIXELS or max(W,H)>MAX_SIDE:
            raise ValueError("Document exceeds pixel budget.")
        a = np.frombuffer(original.samples_mv, np.uint8).reshape(H,W,3)
        spans = []
        all_spans = page.get_texttrace()
        if len(all_spans)>3000:
            raise ValueError("Too many PDF text spans; use source preview.")
        for seq, s in enumerate(all_spans):
            if s.get("type") != 0 or s.get("opacity", 1) < .999 or not s.get("chars") or tuple(s.get("dir", ())) != (1.0,0.0):
                continue
            text = "".join(chr(c[0]) for c in s["chars"] if 0 <= c[0] <= 0x10ffff)
            if not text.strip() or len(text)>500 or "\ufffd" in text:
                continue
            x0,y0,x1,y1 = s["bbox"]
            size = s["size"]*scale
            if not all(math.isfinite(v) for v in (x0,y0,x1,y1,size)) or size < 1 or size > 4000:
                continue
            x0,y0,x1,y1 = max(0,math.floor(x0*scale)-2),max(0,math.floor(y0*scale)-2),min(W,math.ceil(x1*scale)+2),min(H,math.ceil(y1*scale)+2)
            if x1<=x0 or y1<=y0 or (x1-x0)*(y1-y0)>4_000_000:
                continue
            font = s.get("font","Arial")
            col=s.get("color",(0,0,0))
            if len(col)==1: col=col*3
            if len(col)!=3: continue
            color="#"+"".join(f"{max(0,min(255,round(c*255))):02x}" for c in col)
            ox,oy=s["chars"][0][2]
            if not math.isfinite(ox) or not math.isfinite(oy): continue
            spans.append(dict(seq=seq,rect=(x0,y0,x1,y1),str=text,font=_family(font),
                sourceFont=font,size=size,bold=bool(s.get("flags",0)&16) or bool(re.search("bold|black|heavy",font,re.I)),
                italic=bool(s.get("flags",0)&2) or bool(re.search("italic|oblique",font,re.I)),
                color=color,x=ox*scale,y=oy*scale,sourceWidth=max(1,(s["bbox"][2]-s["bbox"][0])*scale)))
        # Reuse only embedded editable/installable TrueType fonts. A subset
        # may not contain new characters; the client must report that fact.
        fonts = {}
        try:
            from fontTools.ttLib import TTFont
            for entry in page.get_fonts(full=True)[:32]:
                name, ext, _, raw = doc.extract_font(entry[0])
                if ext != "ttf" or not raw or len(raw)>1024*1024:
                    continue
                with TTFont(io.BytesIO(raw)) as face:
                    rights = getattr(face.get("OS/2"),"fsType",2)
                    if rights & (2|4|512) or not (rights == 0 or rights & 8):
                        continue
                    cmap = face.getBestCmap() or {}
                if not cmap or len(cmap)>20000: continue
                if sum(len(v["data"]) for v in fonts.values())+len(raw)*4/3>4*1024*1024: break
                key=re.sub(r"^[A-Z]{6}\+", "", name)
                fonts[key]=dict(id="pdf-"+hashlib.sha256(raw).hexdigest()[:20],
                    data="data:font/ttf;base64,"+base64.b64encode(raw).decode("ascii"),
                    codes=list(cmap))
        except Exception:
            pass
        # MuPDF may truncate the PostScript font name by one character.
        # Only repair a unique, one-character-short match to an embedded face.
        for span in spans:
            source = span["sourceFont"]
            if source not in fonts and len(source) >= 12:
                matches = [name for name in fonts if name.startswith(source) and len(name) == len(source)+1]
                if len(matches) == 1:
                    span["sourceFont"] = matches[0]
                    span["font"] = _family(matches[0])
        # Render a text-free copy: preserve graphics, images, links and background.
        # If rendering differs outside text regions, those pixels remain original.
        page.add_redact_annot(page.rect, fill=False, cross_out=False)
        page.apply_redactions(images=0, graphics=0, text=0)
        clean = page.get_pixmap(matrix=mat,alpha=False)
        if (clean.width,clean.height)!=(W,H):
            raise ValueError("Source and clean render dimensions differ.")
        b=np.frombuffer(clean.samples_mv,np.uint8).reshape(H,W,3)
        changed=np.empty((H,W),dtype=bool)
        rows=max(1,WORK_PIXELS//W)
        for y in range(0,H,rows):
            changed[y:y+rows]=np.any(a[y:y+rows]!=b[y:y+rows],axis=2)
        claimed=np.zeros((H,W),dtype=bool)
        background=a.copy()
        layers=[]
        # Smaller adjacent lines claim pixels first. Pixels never appear in more
        # than one cache. This is conservative visual separation, not recovery
        # of the original authoring application's layer hierarchy.
        for s in sorted(spans,key=lambda s:(s["rect"][2]-s["rect"][0])*(s["rect"][3]-s["rect"][1])):
            if len(layers)>=MAX_LAYERS: break
            x0,y0,x1,y1=s["rect"]
            local=changed[y0:y1,x0:x1] & ~claimed[y0:y1,x0:x1]
            if not local.any(): continue
            # Avoid attributing a neighbouring differently coloured text line
            # to this span merely because its font-metric rectangle overlaps.
            ink=np.array([int(s["color"][i:i+2],16) for i in (1,3,5)],dtype=np.float32)
            rows=max(1,WORK_PIXELS//(x1-x0))
            for y in range(y0,y1,rows):
                end=min(y+rows,y1)
                band=local[y-y0:end-y0]
                if not band.any(): continue
                orig=a[y:end,x0:x1].astype(np.float32)
                under=b[y:end,x0:x1].astype(np.float32)
                v=ink-under
                delta=orig-under
                alpha=np.sum(delta*v,axis=2)/np.maximum(np.sum(v*v,axis=2),1)
                err=np.max(np.abs(delta-alpha[:,:,None]*v),axis=2)
                band &= (alpha>=0)&(alpha<=1.04)&(err<=6)
                del orig,under,v,delta,alpha,err
            if not local.any(): continue
            yy=np.flatnonzero(local.any(axis=1))
            xx=np.flatnonzero(local.any(axis=0))
            left,top,right,bottom=int(xx[0]),int(yy[0]),int(xx[-1])+1,int(yy[-1])+1
            rgba=np.zeros((bottom-top,right-left,4),dtype=np.uint8)
            m=local[top:bottom,left:right]
            region=a[y0+top:y0+bottom,x0+left:x0+right]
            np.copyto(rgba[:,:,:3],region,where=m[:,:,None])
            rgba[:,:,3][m]=255
            np.copyto(background[y0:y1,x0:x1],b[y0:y1,x0:x1],where=local[:,:,None])
            claimed[y0:y1,x0:x1]|=local
            del region,m
            t={k:v for k,v in s.items() if k not in ("seq","rect")}
            t["y"]-=t["size"]*.85
            layers.append(dict(seq=s["seq"],x=x0+left,y=y0+top,png=_png(rgba),text=t))
        layers.sort(key=lambda l:l["seq"])
        # Release native page buffers before PNG encoding and optional SVG extraction.
        del a,b,original,clean
        unassigned=0
        rows=max(1,WORK_PIXELS//W)
        for y in range(0,H,rows):
            unassigned+=int((changed[y:y+rows]&~claimed[y:y+rows]).sum())
        del changed,claimed
        background_png=_png(background)
        del background
        result=dict(width=W,height=H,width_mm=w*25.4/72,height_mm=h*25.4/72,dpi=scale*72,pages=doc.page_count,page_index=page_index,background=background_png,
                    layers=layers,fonts=fonts,sourceSpans=len(all_spans),unassignedChangedPixels=unassigned)
        if len(result["background"])+sum(len(l["png"]) for l in layers)+sum(len(f["data"]) for f in fonts.values())>MAX_RESPONSE_BYTES:
            raise ValueError("Editable hydration exceeds transfer budget; use source preview.")
        if include_vectors:
            # Source-derived SVG, not OCR or traced pixels. It remains a candidate
            # until the client compares its actual Fabric render to the protected
            # background. Complex masks, residual source ink and unsupported
            # resources can cause rejection without losing the original.
            try:
                candidate = page.get_svg_image(matrix=mat, text_as_path=True)
                if len(candidate.encode("utf-8")) <= 6 * 1024 * 1024 and candidate.count("<") <= 12000:
                    result["vector_svg"] = candidate
                else:
                    result["vector_notice"] = "Source vector candidate exceeds editor limits."
            except Exception:
                result["vector_notice"] = "Source vector candidate could not be extracted."
        return result
