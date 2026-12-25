"""
Tests for services/cdr_scene_parser.py (v29).

Unit tests use synthetic librevenge streams only, so no customer artwork is
committed. The integration test runs only when GOMZI_CDR_SAMPLE_DIR points at a
local folder of .cdr files and cdr2raw is installed; otherwise it is skipped.
"""

import base64
import io
import json
import os
import shutil

import pytest
from PIL import Image

from services import cdr_scene_parser as cdr


def _tiny_bmp_b64(color=(200, 30, 30)) -> str:
    im = Image.new("RGB", (4, 2), color)
    buf = io.BytesIO()
    im.save(buf, format="BMP")
    return base64.b64encode(buf.getvalue()).decode("ascii")


SYNTHETIC_STREAM = f"""startDocument()
  startPage(svg:height: 4.0000in, svg:width: 2.0000in)
    startLayer ()
      setStyle(draw:fill: solid, draw:fill-color: #ff0000, draw:stroke: none, svg:fill-rule: evenodd)
      drawPath (svg:d: ((librevenge:path-action: M, svg:x: 0.0000in, svg:y: 0.0000in), (librevenge:path-action: L, svg:x: 1.0000in, svg:y: 0.0000in), (librevenge:path-action: C, svg:x1: 1.0000in, svg:y1: 0.5000in, svg:x2: 0.5000in, svg:y2: 1.0000in, svg:x: 0.0000in, svg:y: 1.0000in), (librevenge:path-action: Z)))
    endLayer
    startLayer ()
      startTextObject (fo:padding-bottom: 0.0000in, fo:padding-left: 0.0000in, fo:padding-right: 0.0000in, fo:padding-top: 0.0000in, svg:height: 0.5000in, svg:width: 1.5000in, svg:x: 0.2500in, svg:y: 1.2500in)
        openParagraph ()
          openSpan(fo:color: #1b1918, fo:font-size: 12.0000pt, style:font-name: Arial)
            insertText (NUTRITION FACTS)
          closeSpan
          insertLineBreak
          openSpan(fo:color: #ffffff, fo:font-size: 9.5000pt, style:font-name: Oswald)
            insertText (Serving Size - 1 level scoop ()
            insertSpace
            insertText (35g)
          closeSpan
        closeParagraph
      endTextObject
      startTextObject (fo:padding-bottom: 0.0000in, fo:padding-left: 0.0000in, fo:padding-right: 0.0000in, fo:padding-top: 0.0000in, svg:height: 0.2000in, svg:width: 0.6000in, svg:x: 0.1000in, svg:y: 2.0000in)
        openParagraph ()
          openSpan(fo:color: #1b1918, fo:font-size: 12.0000pt, style:font-name: Arial)
            insertText (10.50 centimeters)
          closeSpan
        closeParagraph
      endTextObject
      setStyle(draw:fill: none, draw:stroke: solid, svg:stroke-color: #00ff00, svg:stroke-linecap: round, svg:stroke-linejoin: round, svg:stroke-width: 0.0100in)
      drawPath (svg:d: ((librevenge:path-action: M, svg:x: 0.0000in, svg:y: 0.0000in), (librevenge:path-action: L, svg:x: 0.0000in, svg:y: 2.0000in)))
      drawGraphicObject (librevenge:mime-type: image/bmp, office:binary-data: {_tiny_bmp_b64()}, svg:height: 1.0000in, svg:width: 2.0000in, svg:x: 0.0000in, svg:y: 1.0000in)
    endLayer
  endPage
endDocument
"""


def _parse(text: str, assets_dir=None):
    return cdr.parse_librevenge_raw(io.StringIO(text), assets_dir=assets_dir, source_name="synthetic.cdr")


def test_page_size_converts_inches_to_millimetres():
    scene = _parse(SYNTHETIC_STREAM)
    page = scene["pages"][0]
    assert page["width_mm"] == pytest.approx(2.0 * 25.4, abs=0.01)
    assert page["height_mm"] == pytest.approx(4.0 * 25.4, abs=0.01)


def test_path_keeps_segments_fill_and_fill_rule():
    scene = _parse(SYNTHETIC_STREAM)
    paths = [o for o in scene["pages"][0]["layers"][0]["objects"] if o["type"] == "path"]
    assert len(paths) == 1
    p = paths[0]
    assert p["fill"] == {"mode": "solid", "color": "#ff0000"}
    assert p["stroke"] is None
    assert p["fill_rule"] == "evenodd"
    actions = [seg[0] for seg in p["segments"]]
    assert actions == ["M", "L", "C", "Z"]
    curve = p["segments"][2]
    assert len(curve) == 7  # C has two control points and an end point
    assert p["bbox_mm"] is not None


def test_stroke_only_path_has_stroke_and_no_fill():
    scene = _parse(SYNTHETIC_STREAM)
    paths = [o for o in scene["pages"][0]["layers"][1]["objects"] if o["type"] == "path"]
    assert len(paths) == 1
    assert paths[0]["fill"] is None
    assert paths[0]["stroke"]["color"] == "#00ff00"
    assert paths[0]["stroke"]["width_mm"] == pytest.approx(0.01 * 25.4, abs=0.001)


def test_live_text_runs_keep_font_size_colour_and_content():
    scene = _parse(SYNTHETIC_STREAM)
    texts = [o for o in scene["pages"][0]["layers"][1]["objects"] if o["type"] == "text" and not o["dimension"]]
    assert len(texts) == 1
    t = texts[0]
    assert "NUTRITION FACTS" in t["text"]
    first = t["runs"][0]
    assert first["font"] == "Arial"
    assert first["size_pt"] == pytest.approx(12.0)
    assert first["color"] == "#1b1918"
    oswald = [r for r in t["runs"] if r["font"] == "Oswald"]
    assert oswald and oswald[0]["size_pt"] == pytest.approx(9.5)
    assert oswald[0]["color"] == "#ffffff"


def test_parentheses_inside_text_are_kept():
    scene = _parse(SYNTHETIC_STREAM)
    texts = [o for o in scene["pages"][0]["layers"][1]["objects"] if o["type"] == "text" and not o["dimension"]]
    assert "Serving Size - 1 level scoop (" in texts[0]["text"]


def test_insert_space_and_line_break_tokens_are_handled():
    scene = _parse(SYNTHETIC_STREAM)
    texts = [o for o in scene["pages"][0]["layers"][1]["objects"] if o["type"] == "text" and not o["dimension"]]
    assert "\n" in texts[0]["text"]
    assert "scoop ( 35g" in texts[0]["text"]
    assert not any("insertSpace" in w for w in scene["warnings"])


def test_dimension_annotations_are_flagged_not_as_label_text():
    scene = _parse(SYNTHETIC_STREAM)
    dims = [o for o in scene["pages"][0]["layers"][1]["objects"] if o["type"] == "text" and o["dimension"]]
    assert len(dims) == 1
    assert dims[0]["text"] == "10.50 centimeters"
    assert scene["editability"]["dimension_annotations_skipped"] == 1


def test_embedded_bitmap_is_decoded_to_png_asset(tmp_path):
    scene = _parse(SYNTHETIC_STREAM, assets_dir=str(tmp_path))
    images = [o for o in scene["pages"][0]["layers"][1]["objects"] if o["type"] == "image"]
    assert len(images) == 1
    img = images[0]
    assert img["asset"] == "asset_0000.png"
    assert img["pixel_size"] == [4, 2]
    assert os.path.isfile(os.path.join(tmp_path, img["asset"]))
    assert img["box_mm"][2] == pytest.approx(2.0 * 25.4, abs=0.01)


def test_classification_rules():
    raster_only = {"pages": [{"layers": [{"objects": [
        {"type": "path", "segments": [["M", 0, 0], ["Z"]], "bbox_mm": None},
        {"type": "image", "asset": "a.png"},
    ]}]}]}
    assert cdr.classify_scene(raster_only) == "raster"

    vector_text = {"pages": [{"layers": [{"objects": [
        *[{"type": "path", "segments": [], "bbox_mm": None} for _ in range(5)],
        {"type": "text", "text": "HELLO", "dimension": False, "runs": []},
    ]}]}]}
    assert cdr.classify_scene(vector_text) == "vector_text"

    mixed = {"pages": [{"layers": [{"objects": [
        *[{"type": "path", "segments": [], "bbox_mm": None} for _ in range(5)],
        {"type": "image", "asset": "a.png"},
    ]}]}]}
    assert cdr.classify_scene(mixed) == "mixed"

    assert cdr.classify_scene({"pages": [{"layers": [{"objects": []}]}]}) == "empty"


def test_unknown_tokens_are_reported_not_silently_dropped():
    stream = "startPage(svg:height: 1.0000in, svg:width: 1.0000in)\nmysteryToken (x: 1)\nendPage\n"
    scene = _parse(stream)
    assert scene["stats"]["unknown_tokens"] == 1
    assert any("mysteryToken" in w for w in scene["warnings"])


def test_missing_page_defaults_to_a4_with_warning():
    scene = _parse("setStyle(draw:fill: none, draw:stroke: none)\n")
    assert scene["pages"][0]["width_mm"] == pytest.approx(8.27 * 25.4, abs=0.1)
    assert any("A4" in w for w in scene["warnings"])


def test_converter_missing_is_reported_cleanly(monkeypatch, tmp_path):
    monkeypatch.setenv("GOMZI_CDR2RAW_BIN", "definitely-not-a-real-binary-xyz")
    fake = tmp_path / "x.cdr"
    fake.write_bytes(b"PK\x03\x04")
    with pytest.raises(cdr.CdrConversionError, match="not installed"):
        cdr.convert_cdr_file(str(fake), str(tmp_path / "out"))


def test_scene_is_json_serialisable(tmp_path):
    scene = _parse(SYNTHETIC_STREAM, assets_dir=str(tmp_path))
    json.dumps(scene)
    assert scene["schema"] == cdr.SCENE_SCHEMA


@pytest.mark.skipif(
    not os.getenv("GOMZI_CDR_SAMPLE_DIR") or not shutil.which(os.getenv("GOMZI_CDR2RAW_BIN", "cdr2raw")),
    reason="needs GOMZI_CDR_SAMPLE_DIR (local customer samples, not committed) and cdr2raw",
)
def test_integration_converts_every_local_sample(tmp_path):
    sample_dir = os.getenv("GOMZI_CDR_SAMPLE_DIR")
    names = [n for n in os.listdir(sample_dir) if n.lower().endswith(".cdr")]
    assert names, "sample directory contains no .cdr files"
    for name in names:
        scene = cdr.convert_cdr_file(os.path.join(sample_dir, name), str(tmp_path / os.path.splitext(name)[0]))
        assert scene["classification"] in {"raster", "vector", "vector_text", "text", "mixed", "empty"}
        assert scene["pages"], f"{name}: no pages parsed"
