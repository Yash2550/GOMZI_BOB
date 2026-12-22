"""
Pure-Python Adobe Photoshop (.psd) Writer with Genuine Editable Type Layers (TySh)
and Semantic Layer Groups (lsct), validated independently via psd-tools.

Produces Photoshop PSD v1 (8-bit RGB/RGBA) files where every text region is an
authentic Photoshop Type Tool Object Setting ('TySh') layer—NOT a flattened
raster bitmap—so designers can open the .psd in Adobe Photoshop and edit wording,
font, size, color, and alignment directly with the Type (T) tool.
"""
from __future__ import annotations

import io
import math
import struct
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont


def _pad2(data: bytes) -> bytes:
    return data + (b"\x00" if (len(data) & 1) else b"")


def _pad4(data: bytes) -> bytes:
    rem = len(data) & 3
    return data + (b"\x00" * (4 - rem) if rem else b"")


def _pascal_str(s: str, pad_to: int = 4) -> bytes:
    raw = s.encode("ascii", errors="replace")[:255]
    out = bytes([len(raw)]) + raw
    rem = len(out) % pad_to
    if rem:
        out += b"\x00" * (pad_to - rem)
    return out


def _unicode_str(s: str) -> bytes:
    """Photoshop Unicode string: uint32 char count + UTF-16BE bytes (+ null-safe)."""
    u16 = s.encode("utf-16-be")
    return struct.pack(">I", len(s)) + u16


def _desc_key(key: str) -> bytes:
    if len(key) == 4:
        return struct.pack(">I", 0) + key.encode("ascii")
    raw = key.encode("ascii", errors="replace")
    return struct.pack(">I", len(raw)) + raw


def _desc_id(class_id: str) -> bytes:
    if len(class_id) == 4:
        return struct.pack(">I", 0) + class_id.encode("ascii")
    raw = class_id.encode("ascii", errors="replace")
    return struct.pack(">I", len(raw)) + raw


def _parse_hex_rgb(hex_color: str) -> Tuple[int, int, int]:
    h = str(hex_color or "#202820").strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        return (32, 40, 32)
    try:
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    except Exception:
        return (32, 40, 32)


def _escape_engine_str(s: str) -> str:
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _build_engine_data(
    text: str,
    ps_font: str,
    font_size: float,
    rgb: Tuple[int, int, int],
    tracking: int = 0,
    alignment: str = "left",
) -> bytes:
    """
    Build Photoshop EngineData (Cos/PDF-like dictionary) defining StyleRun,
    ParagraphRun, and ResourceDict FontSet for a genuine Photoshop Type layer.
    """
    # Photoshop EngineData stores text with \r line endings
    clean_txt = (text or "").replace("\r\n", "\r").replace("\n", "\r")
    txt_len = len(clean_txt) + 1  # EngineData includes trailing \r

    # UTF-16BE BOM string inside parentheses for EngineData
    utf16_payload = b"\xfe\xff" + (clean_txt + "\r").encode("utf-16-be")
    # Escape \, (, ) bytes in UTF-16BE payload carefully
    escaped_bytes = bytearray()
    for b in utf16_payload:
        if b in (ord("\\"), ord("("), ord(")")):
            escaped_bytes.append(ord("\\"))
        escaped_bytes.append(b)

    r_f = round(rgb[0] / 255.0, 4)
    g_f = round(rgb[1] / 255.0, 4)
    b_f = round(rgb[2] / 255.0, 4)
    just_map = {"left": 0, "right": 1, "center": 2, "justify": 3}
    just_code = just_map.get(str(alignment or "left").lower(), 0)
    ps_escaped = _escape_engine_str(ps_font or "Montserrat-Regular")
    fs_val = round(max(4.0, float(font_size or 16.0)), 2)

    head = (
        b"\n<<\n"
        b"  /EngineDict\n"
        b"  <<\n"
        b"    /Editor\n"
        b"    <<\n"
        b"      /Text (" + bytes(escaped_bytes) + b")\n"
        b"    >>\n"
        b"    /ParagraphRun\n"
        b"    <<\n"
        b"      /DefaultRunData\n"
        b"      <<\n"
        b"        /ParagraphSheet\n"
        b"        <<\n"
        b"          /DefaultStyleSheet 0\n"
        b"          /Properties << >>\n"
        b"        >>\n"
        b"        /Adjustments\n"
        b"        <<\n"
        b"          /Axis [ 1.0 0.0 1.0 ]\n"
        b"          /XY [ 0.0 0.0 ]\n"
        b"        >>\n"
        b"      >>\n"
        b"      /RunArray\n"
        b"      [\n"
        b"        <<\n"
        b"          /ParagraphSheet\n"
        b"          <<\n"
        b"            /DefaultStyleSheet 0\n"
        b"            /Properties\n"
        b"            <<\n" +
        f"              /Justification {just_code}\n".encode("ascii") +
        b"            >>\n" +
        b"          >>\n"
        b"          /Adjustments\n"
        b"          <<\n"
        b"            /Axis [ 1.0 0.0 1.0 ]\n"
        b"            /XY [ 0.0 0.0 ]\n"
        b"          >>\n"
        b"        >>\n"
        b"      ]\n" +
        f"      /RunLengthArray [ {txt_len} ]\n".encode("ascii") +
        b"      /IsJoinable 1\n" +
        b"    >>\n"
        b"    /StyleRun\n"
        b"    <<\n"
        b"      /DefaultRunData\n"
        b"      <<\n"
        b"        /StyleSheet\n"
        b"        <<\n"
        b"          /StyleSheetData << >>\n"
        b"        >>\n"
        b"      >>\n"
        b"      /RunArray\n"
        b"      [\n"
        b"        <<\n"
        b"          /StyleSheet\n"
        b"          <<\n"
        b"            /StyleSheetData\n"
        b"            <<\n"
        b"              /Font 0\n" +
        f"              /FontSize {fs_val}\n".encode("ascii") +
        b"              /FauxBold false\n" +
        b"              /FauxItalic false\n" +
        b"              /AutoLeading true\n" +
        f"              /Tracking {int(tracking or 0)}\n".encode("ascii") +
        b"              /FillColor\n" +
        b"              <<\n" +
        b"                /Type 1\n" +
        f"                /Values [ 1.0 {r_f} {g_f} {b_f} ]\n".encode("ascii") +
        b"              >>\n" +
        b"            >>\n"
        b"          >>\n"
        b"        >>\n"
        b"      ]\n" +
        f"      /RunLengthArray [ {txt_len} ]\n".encode("ascii") +
        b"      /IsJoinable 2\n" +
        b"    >>\n"
        b"    /GridInfo\n"
        b"    <<\n"
        b"      /GridIsOn false\n"
        b"      /ShowGrid false\n"
        b"      /GridSize 18.0\n"
        b"      /GridLeading 22.0\n"
        b"    >>\n"
        b"  >>\n"
        b"  /ResourceDict\n"
        b"  <<\n"
        b"    /FontSet\n"
        b"    [\n"
        b"      <<\n" +
        f"        /Name ({ps_escaped})\n".encode("ascii") +
        b"        /Script 0\n" +
        b"        /FontType 0\n"
        b"        /Synthetic 0\n"
        b"      >>\n"
        b"    ]\n"
        b"  >>\n"
        b"  /DocumentResources\n"
        b"  <<\n"
        b"    /FontSet\n"
        b"    [\n"
        b"      <<\n" +
        f"        /Name ({ps_escaped})\n".encode("ascii") +
        b"        /Script 0\n" +
        b"        /FontType 0\n"
        b"        /Synthetic 0\n"
        b"      >>\n"
        b"    ]\n"
        b"  >>\n"
        b">>\n"
    )
    return head


def _build_tysh_block(
    text: str,
    ps_font: str,
    font_size: float,
    rgb: Tuple[int, int, int],
    left: float,
    top: float,
    width: float,
    height: float,
    angle_deg: float = 0.0,
    tracking: int = 0,
    alignment: str = "left",
) -> bytes:
    """Build complete TySh (Type Tool Object Setting) tagged layer block."""
    rad = math.radians(float(angle_deg or 0.0))
    cos_a = math.cos(rad)
    sin_a = math.sin(rad)
    # Anchor at baseline-left (approx 82% down the bounding box)
    tx = float(left)
    ty = float(top) + float(height) * 0.80

    # 1. TySh header: version (uint16 = 1) + 6-double transform matrix
    out = bytearray()
    out += struct.pack(">H", 1)
    out += struct.pack(">6d", cos_a, sin_a, -sin_a, cos_a, tx, ty)

    # 2. Text descriptor: textVersion (uint16 = 50) + descriptorVersion (uint32 = 16)
    out += struct.pack(">HI", 50, 16)
    # Descriptor header: class name (Unicode) + classID ('TxLr') + item count
    out += _unicode_str("")
    out += _desc_id("TxLr")
    engine_bytes = _build_engine_data(text, ps_font, font_size, rgb, tracking=tracking, alignment=alignment)
    out += struct.pack(">I", 4)  # 4 items: Txt , Ornt, bounds, EngineData

    # Item 1: 'Txt ' (TEXT)
    out += _desc_key("Txt ")
    out += b"TEXT"
    out += _unicode_str((text or "").replace("\n", "\r"))

    # Item 2: 'Ornt' (enum -> 'Ornt' / 'Hrzn')
    out += _desc_key("Ornt")
    out += b"enum"
    out += _desc_id("Ornt")
    out += _desc_id("Hrzn")

    # Item 3: 'bounds' (Objc -> 'bounds' / 'Rctn')
    out += _desc_key("bounds")
    out += b"Objc"
    out += _unicode_str("")
    out += _desc_id("Rctn")
    out += struct.pack(">I", 4)
    for k, v in (("Top ", 0.0), ("Left", 0.0), ("Btom", float(height)), ("Rght", float(width))):
        out += _desc_key(k)
        out += b"UntF"
        out += b"#Pxl"
        out += struct.pack(">d", v)

    # Item 4: 'EngineData' (tdta)
    out += _desc_key("EngineData")
    out += b"tdta"
    out += struct.pack(">I", len(engine_bytes))
    out += engine_bytes

    # 3. Warp descriptor: warpVersion (uint16 = 1) + descriptorVersion (uint32 = 16)
    out += struct.pack(">HI", 1, 16)
    out += _unicode_str("")
    out += _desc_id("warp")
    out += struct.pack(">I", 1)
    out += _desc_key("warpStyle")
    out += b"enum"
    out += _desc_id("warpStyle")
    out += _desc_id("warpNone")

    # 4. Left, Top, Right, Bottom (4x float64)
    out += struct.pack(">4d", float(left), float(top), float(left + width), float(top + height))
    return bytes(out)


def _tagged_block(key: str, data: bytes) -> bytes:
    padded = _pad4(data)
    return b"8BIM" + key.encode("ascii") + struct.pack(">I", len(padded)) + padded


def _encode_raw_channels(rgba_arr: np.ndarray) -> Tuple[List[Tuple[int, bytes]], int]:
    """Encode a HxWx4 uint8 RGBA array as PSD raw channel blocks (ch_id, data)."""
    # Channel order: -1 (Alpha), 0 (R), 1 (G), 2 (B)
    ch_map = [(-1, rgba_arr[:, :, 3]), (0, rgba_arr[:, :, 0]), (1, rgba_arr[:, :, 1]), (2, rgba_arr[:, :, 2])]
    out = []
    for cid, plane in ch_map:
        raw = struct.pack(">H", 0) + plane.tobytes()  # compression=0 (raw)
        out.append((cid, raw))
    return out, (rgba_arr.shape[0] * rgba_arr.shape[1])


def write_editable_psd(
    width: int,
    height: int,
    grouped_regions: List[Tuple[str, List[Dict[str, Any]]]],
    background_image: Optional[Image.Image] = None,
    original_reference_image: Optional[Image.Image] = None,
    dpi: int = 300,
) -> bytes:
    """
    Build a complete PSD file with:
      - Optional hidden 'Original Reference' layer (Full Editable mode)
      - Optional 'Cleaned Background' pixel layer (Full Editable mode)
      - Semantic Photoshop layer groups ('01 - Product Name', etc.)
      - Genuine Photoshop Type layers ('TySh') for every text region
      - Rendered composite preview image
    """
    W = max(16, int(width))
    H = max(16, int(height))

    # Build flat layer specs in bottom-to-top PSD order
    # Note: In PSD, a group opens with a Divider (type=3, name='</Layer group>')
    # at the bottom, followed by its child layers, and closes with Group Header (type=1/2) at the top.
    layer_specs: List[Dict[str, Any]] = []

    if original_reference_image is not None:
        ref_rgba = np.array(original_reference_image.convert("RGBA").resize((W, H), Image.Resampling.LANCZOS), dtype=np.uint8)
        layer_specs.append({
            "name": "Original Reference (Locked)",
            "top": 0, "left": 0, "bottom": H, "right": W,
            "visible": False, "opacity": 255, "rgba": ref_rgba, "extra": b"",
        })

    if background_image is not None:
        bg_rgba = np.array(background_image.convert("RGBA").resize((W, H), Image.Resampling.LANCZOS), dtype=np.uint8)
        layer_specs.append({
            "name": "Background Artwork",
            "top": 0, "left": 0, "bottom": H, "right": W,
            "visible": True, "opacity": 255, "rgba": bg_rgba, "extra": b"",
        })

    # Composite preview canvas for PSD merged image & thumbnail
    comp = (
        background_image.convert("RGBA").resize((W, H), Image.Resampling.LANCZOS)
        if background_image is not None
        else Image.new("RGBA", (W, H), (0, 0, 0, 0))
    )
    comp_draw = ImageDraw.Draw(comp)

    for group_name, regions in grouped_regions:
        if not regions:
            continue
        # Bottom of group: section divider
        lsct_close = struct.pack(">I", 3)  # 3 = bounding section divider
        layer_specs.append({
            "name": "</Layer group>",
            "top": 0, "left": 0, "bottom": 0, "right": 0,
            "visible": True, "opacity": 255, "rgba": np.zeros((0, 0, 4), dtype=np.uint8),
            "extra": _tagged_block("lsct", lsct_close),
        })

        for reg in regions:
            txt = str(reg.get("current_text") or reg.get("text") or "").strip()
            if not txt:
                continue
            rx = max(0, min(W - 4, int(round(reg.get("left", 0)))))
            ry = max(0, min(H - 4, int(round(reg.get("top", 0)))))
            rw = max(8, min(W - rx, int(round(reg.get("width", 60)))))
            rh = max(8, min(H - ry, int(round(reg.get("height", 20)))))
            fs = float(reg.get("font_size_px") or reg.get("fontSize") or max(10.0, rh * 0.78))
            ps_font = str(reg.get("font_postscript_name") or reg.get("font_family") or reg.get("fontFamily") or "Montserrat-Regular")
            fill_hex = str(reg.get("fill") or reg.get("color") or "#202820")
            rgb = _parse_hex_rgb(fill_hex)
            ang = float(reg.get("rotation") or reg.get("angle") or 0.0)
            trk = int(reg.get("tracking") or reg.get("charSpacing") or 0)
            aln = str(reg.get("alignment") or reg.get("align") or "left")

            tysh_data = _build_tysh_block(
                text=txt, ps_font=ps_font, font_size=fs, rgb=rgb,
                left=rx, top=ry, width=rw, height=rh,
                angle_deg=ang, tracking=trk, alignment=aln,
            )
            # Render preview pixels into composite & minimal 1x1 channel placeholder for Type layer
            try:
                fnt = ImageFont.truetype(r"C:\Windows\Fonts\arialbd.ttf", max(8, int(round(fs))))
            except Exception:
                fnt = ImageFont.load_default()
            comp_draw.text((rx, ry), txt, fill=(rgb[0], rgb[1], rgb[2], 255), font=fnt)

            layer_specs.append({
                "name": txt[:48],
                "top": ry, "left": rx, "bottom": ry + 1, "right": rx + 1,
                "visible": True, "opacity": int(round(float(reg.get("opacity", 1.0)) * 255)),
                "rgba": np.array([[[rgb[0], rgb[1], rgb[2], 255]]], dtype=np.uint8),
                "extra": _tagged_block("TySh", tysh_data),
            })

        # Top of group: open folder header
        lsct_open = struct.pack(">I", 1) + b"8BIMnorm"  # 1 = open folder
        layer_specs.append({
            "name": group_name[:48],
            "top": 0, "left": 0, "bottom": 0, "right": 0,
            "visible": True, "opacity": 255, "rgba": np.zeros((0, 0, 4), dtype=np.uint8),
            "extra": _tagged_block("lsct", lsct_open),
        })

    # Encode Layer Records & Channel Data
    records_buf = bytearray()
    channels_buf = bytearray()
    for spec in layer_specs:
        ch_list, _ = _encode_raw_channels(spec["rgba"])
        records_buf += struct.pack(">4i", spec["top"], spec["left"], spec["bottom"], spec["right"])
        records_buf += struct.pack(">H", len(ch_list))
        for cid, cdata in ch_list:
            records_buf += struct.pack(">hI", cid, len(cdata))
            channels_buf += cdata
        records_buf += b"8BIMnorm"
        flags = 0 if spec["visible"] else 2
        records_buf += struct.pack(">4B", spec["opacity"], 0, flags, 0)
        extra_data = bytearray()
        extra_data += struct.pack(">II", 0, 0)  # mask data=0, blending ranges=0
        extra_data += _pascal_str(spec["name"], pad_to=4)
        extra_data += _tagged_block("luni", _unicode_str(spec["name"]))
        extra_data += spec["extra"]
        records_buf += struct.pack(">I", len(extra_data)) + extra_data

    layer_info = bytearray()
    layer_info += struct.pack(">h", len(layer_specs))
    layer_info += records_buf
    layer_info += channels_buf
    layer_info_padded = _pad2(bytes(layer_info))

    layer_and_mask = bytearray()
    layer_and_mask += struct.pack(">I", len(layer_info_padded))
    layer_and_mask += layer_info_padded
    layer_and_mask += struct.pack(">I", 0)  # global layer mask info = 0
    lm_bytes = struct.pack(">I", len(layer_and_mask)) + layer_and_mask

    # Resolution Image Resource (0x03ED)
    res_data = struct.pack(">IHH", int(dpi * 65536), 1, 1) + struct.pack(">IHH", int(dpi * 65536), 1, 1)
    res_block = b"8BIM" + struct.pack(">H", 0x03ED) + b"\x00\x00" + struct.pack(">I", len(res_data)) + _pad2(res_data)

    # Composite Image Data (4 channels: R, G, B, A planar raw)
    comp_arr = np.array(comp, dtype=np.uint8)
    comp_bytes = bytearray()
    comp_bytes += struct.pack(">H", 0)  # raw
    for ch_idx in (0, 1, 2, 3):
        comp_bytes += comp_arr[:, :, ch_idx].tobytes()

    # Assemble full PSD
    psd = bytearray()
    psd += struct.pack(">4sH6sHIIHH", b"8BPS", 1, b"\x00" * 6, 4, H, W, 8, 3)  # RGB 8-bit 4-ch
    psd += struct.pack(">I", 0)  # Color Mode Data = 0
    psd += struct.pack(">I", len(res_block)) + res_block  # Image Resources
    psd += lm_bytes
    psd += comp_bytes
    return bytes(psd)
