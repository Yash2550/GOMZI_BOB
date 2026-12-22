"""
Reproducible Pure-Python GLB 2.0 Digital Twin Builder for GOMZI BOB PRO.

Constructs revolved commercial jar bodies, ribbed screw closures, and calibrated
cylindrical label wrap surfaces directly from verified millimeter dimensions in
services/packaging_digital_twin_registry.py, then validates every GLB 2.0 file.
"""
from __future__ import annotations

import json
import math
import os
import struct
import sys
from typing import Any, Dict, List, Tuple

import numpy as np

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from services.packaging_digital_twin_registry import (
    COMMERCIAL_DIGITAL_TWINS,
    validate_all_registry_glbs,
    validate_glb_file,
)


def _build_revolved_mesh(
    profile_rz: List[Tuple[float, float]],
    radial_segments: int = 64,
    rib_count: int = 0,
    rib_depth_m: float = 0.0,
    rib_y_range: Tuple[float, float] = (0.0, 0.0),
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Builds a smooth revolved surface (positions, normals, uvs, indices) in meters."""
    n_prof = len(profile_rz)
    n_ring = radial_segments + 1
    positions = np.zeros((n_prof * n_ring, 3), dtype=np.float32)
    uvs = np.zeros((n_prof * n_ring, 2), dtype=np.float32)

    y_vals = [p[1] for p in profile_rz]
    y_min, y_max = min(y_vals), max(y_vals)
    y_span = max(1e-6, y_max - y_min)

    for i, (r_base, y) in enumerate(profile_rz):
        v = (y - y_min) / y_span
        in_rib_band = rib_count > 0 and rib_depth_m > 0 and (rib_y_range[0] <= y <= rib_y_range[1])
        for j in range(n_ring):
            u = j / radial_segments
            theta = u * 2.0 * math.pi
            r = r_base
            if in_rib_band and r_base > 0.002:
                r += rib_depth_m * max(0.0, math.cos(theta * rib_count))
            idx = i * n_ring + j
            positions[idx, 0] = r * math.sin(theta)
            positions[idx, 1] = y
            positions[idx, 2] = r * math.cos(theta)
            uvs[idx, 0] = u
            uvs[idx, 1] = 1.0 - v

    indices: List[int] = []
    for i in range(n_prof - 1):
        for j in range(radial_segments):
            a = i * n_ring + j
            b = (i + 1) * n_ring + j
            c = (i + 1) * n_ring + (j + 1)
            d = i * n_ring + (j + 1)
            indices.extend([a, d, b, b, d, c])
    idx_arr = np.array(indices, dtype=np.uint32)

    # Smooth vertex normals via face accumulation
    normals = np.zeros_like(positions)
    tris = idx_arr.reshape(-1, 3)
    v0 = positions[tris[:, 0]]
    v1 = positions[tris[:, 1]]
    v2 = positions[tris[:, 2]]
    fn = np.cross(v1 - v0, v2 - v0)
    for k in range(3):
        np.add.at(normals, tris[:, k], fn)
    # Weld normals across the j=0 / j=radial_segments seam for smooth cylindrical shading
    for i in range(n_prof):
        a_idx = i * n_ring
        b_idx = i * n_ring + radial_segments
        avg = normals[a_idx] + normals[b_idx]
        normals[a_idx] = avg
        normals[b_idx] = avg
    norms = np.linalg.norm(normals, axis=1, keepdims=True)
    norms = np.where(norms < 1e-8, 1.0, norms)
    normals = (normals / norms).astype(np.float32)

    return positions, normals, uvs, idx_arr


def _build_label_wrap_mesh(
    radius_m: float,
    y_bottom_m: float,
    y_top_m: float,
    seam_gap_mm: float = 6.0,
    radial_segments: int = 64,
    vertical_segments: int = 8,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Builds a cylindrical label sleeve centered at +Z (front) with seam at -Z."""
    circumference_mm = 2.0 * math.pi * (radius_m * 1000.0)
    gap_angle = min(0.35, (seam_gap_mm / max(1.0, circumference_mm)) * 2.0 * math.pi)
    arc = 2.0 * math.pi - gap_angle
    start_theta = -arc / 2.0  # +Z is theta=0, seam is at +/-pi (-Z)

    n_ring = radial_segments + 1
    n_v = vertical_segments + 1
    positions = np.zeros((n_v * n_ring, 3), dtype=np.float32)
    normals = np.zeros((n_v * n_ring, 3), dtype=np.float32)
    uvs = np.zeros((n_v * n_ring, 2), dtype=np.float32)

    for i in range(n_v):
        v = i / vertical_segments
        y = y_bottom_m + v * (y_top_m - y_bottom_m)
        for j in range(n_ring):
            u = j / radial_segments
            theta = start_theta + u * arc
            nx = math.sin(theta)
            nz = math.cos(theta)
            idx = i * n_ring + j
            positions[idx, 0] = radius_m * nx
            positions[idx, 1] = y
            positions[idx, 2] = radius_m * nz
            normals[idx, 0] = nx
            normals[idx, 1] = 0.0
            normals[idx, 2] = nz
            uvs[idx, 0] = u
            uvs[idx, 1] = 1.0 - v

    indices: List[int] = []
    for i in range(vertical_segments):
        for j in range(radial_segments):
            a = i * n_ring + j
            b = (i + 1) * n_ring + j
            c = (i + 1) * n_ring + (j + 1)
            d = i * n_ring + (j + 1)
            indices.extend([a, d, b, b, d, c])
    return positions, normals, uvs, np.array(indices, dtype=np.uint32)


def _pack_glb(primitives_spec: List[Dict[str, Any]], materials_spec: List[Dict[str, Any]]) -> bytes:
    """Packs multiple named mesh primitives into a valid GLB 2.0 binary."""
    bin_chunks: List[bytes] = []
    buffer_views: List[Dict[str, Any]] = []
    accessors: List[Dict[str, Any]] = []
    meshes: List[Dict[str, Any]] = []
    nodes: List[Dict[str, Any]] = []

    def append_data(arr: np.ndarray, target: int, acc_type: str, comp_type: int, with_minmax: bool = False) -> int:
        raw = arr.tobytes()
        offset = sum(len(c) for c in bin_chunks)
        pad = (4 - (len(raw) % 4)) % 4
        bin_chunks.append(raw + (b"\x00" * pad))
        bv_idx = len(buffer_views)
        buffer_views.append({
            "buffer": 0,
            "byteOffset": offset,
            "byteLength": len(raw),
            "target": target,
        })
        acc: Dict[str, Any] = {
            "bufferView": bv_idx,
            "componentType": comp_type,
            "count": int(arr.shape[0]),
            "type": acc_type,
        }
        if with_minmax and arr.ndim == 2:
            acc["min"] = [float(x) for x in arr.min(axis=0)]
            acc["max"] = [float(x) for x in arr.max(axis=0)]
        acc_idx = len(accessors)
        accessors.append(acc)
        return acc_idx

    for idx, spec in enumerate(primitives_spec):
        pos_idx = append_data(spec["positions"], 34962, "VEC3", 5126, with_minmax=True)
        norm_idx = append_data(spec["normals"], 34962, "VEC3", 5126)
        uv_idx = append_data(spec["uvs"], 34962, "VEC2", 5126)
        ind_idx = append_data(spec["indices"], 34963, "SCALAR", 5125)
        meshes.append({
            "name": spec["name"],
            "primitives": [{
                "attributes": {"POSITION": pos_idx, "NORMAL": norm_idx, "TEXCOORD_0": uv_idx},
                "indices": ind_idx,
                "material": spec["material_index"],
            }],
        })
        nodes.append({"name": spec["name"], "mesh": idx})

    bin_bytes = b"".join(bin_chunks)
    gltf = {
        "asset": {"version": "2.0", "generator": "GOMZI BOB PRO Digital Twin Builder 1.0"},
        "scene": 0,
        "scenes": [{"name": "DigitalTwinScene", "nodes": list(range(len(nodes)))}],
        "nodes": nodes,
        "meshes": meshes,
        "materials": materials_spec,
        "buffers": [{"byteLength": len(bin_bytes)}],
        "bufferViews": buffer_views,
        "accessors": accessors,
    }
    json_bytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    json_pad = (4 - (len(json_bytes) % 4)) % 4
    json_bytes += b" " * json_pad

    bin_pad = (4 - (len(bin_bytes) % 4)) % 4
    bin_bytes += b"\x00" * bin_pad

    total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_bytes)
    header = struct.pack("<4sII", b"glTF", 2, total_len)
    json_hdr = struct.pack("<I4s", len(json_bytes), b"JSON")
    bin_hdr = struct.pack("<I4s", len(bin_bytes), b"BIN\x00")
    return header + json_hdr + json_bytes + bin_hdr + bin_bytes


def build_jar_glb(twin: Dict[str, Any], out_path: str) -> Dict[str, Any]:
    """Builds and writes a commercial jar GLB 2.0 digital twin from its dimensions_mm."""
    d = twin["dimensions_mm"]
    mm = 0.001
    r_max = (d["max_diameter"] * 0.5) * mm
    r_base = (d.get("base_diameter", d["max_diameter"] * 0.94) * 0.5) * mm
    r_panel = (d.get("label_panel_diameter", d["max_diameter"] - 0.6) * 0.5) * mm
    r_neck = (d["neck_outer_diameter"] * 0.5) * mm
    r_cap = (d["lid_diameter"] * 0.5) * mm

    h_total = d["overall_height"] * mm
    h_body = d["body_height"] * mm
    h_lid = d["lid_height"] * mm
    h_shoulder = d.get("shoulder_height", max(6.0, d["overall_height"] * 0.09)) * mm

    # Label panel vertical band
    lbl_h = twin["printable_surfaces"]["front_wrap"]["height_mm"] * mm
    panel_start = max(4.0 * mm, (h_body - h_shoulder - lbl_h) * 0.5)
    panel_end = min(h_body - h_shoulder - 2.0 * mm, panel_start + lbl_h)

    body_profile = [
        (0.0, 0.0),
        (r_base * 0.72, 0.0),
        (r_base * 0.78, 1.5 * mm),
        (r_base, 1.5 * mm),
        (r_max, 5.5 * mm),
        (r_max, max(6.0 * mm, panel_start - 1.5 * mm)),
        (r_panel, panel_start),
        (r_panel, panel_end),
        (r_max, min(h_body - h_shoulder, panel_end + 1.5 * mm)),
        (r_max * 0.95, h_body - h_shoulder * 0.65),
        (r_neck * 1.04, h_body - 3.0 * mm),
        (r_neck, h_body - 2.0 * mm),
        (r_neck, h_total - 2.5 * mm),
        (r_neck * 0.88, h_total - 2.5 * mm),
    ]
    b_pos, b_norm, b_uv, b_ind = _build_revolved_mesh(body_profile, radial_segments=64)

    cap_y0 = h_total - h_lid
    cap_profile = [
        (r_neck * 1.01, cap_y0),
        (r_cap * 1.01, cap_y0),
        (r_cap, cap_y0 + 2.0 * mm),
        (r_cap, h_total - 2.2 * mm),
        (r_cap * 0.96, h_total - 0.6 * mm),
        (r_cap * 0.86, h_total),
        (0.0, h_total),
    ]
    rib_count = int(twin.get("closure_dimensions", {}).get("rib_count") or 72)
    c_pos, c_norm, c_uv, c_ind = _build_revolved_mesh(
        cap_profile,
        radial_segments=96,
        rib_count=rib_count,
        rib_depth_m=0.45 * mm,
        rib_y_range=(cap_y0 + 2.2 * mm, h_total - 2.5 * mm),
    )

    l_pos, l_norm, l_uv, l_ind = _build_label_wrap_mesh(
        radius_m=r_panel + 0.25 * mm,
        y_bottom_m=panel_start,
        y_top_m=panel_end,
        seam_gap_mm=float(twin["printable_surfaces"]["front_wrap"].get("seam_gap_mm", 6.0)),
    )

    is_pet = str(twin.get("material", "HDPE")).upper() == "PET"
    body_mat = {
        "name": f"{twin['material']}_Body",
        "pbrMetallicRoughness": {
            "baseColorFactor": [0.88, 0.92, 0.95, 0.42] if is_pet else [0.11, 0.12, 0.13, 1.0],
            "metallicFactor": 0.0,
            "roughnessFactor": 0.12 if is_pet else 0.36,
        },
        "alphaMode": "BLEND" if is_pet else "OPAQUE",
    }
    cap_mat = {
        "name": "PP_Ribbed_Cap",
        "pbrMetallicRoughness": {
            "baseColorFactor": [0.09, 0.10, 0.11, 1.0],
            "metallicFactor": 0.0,
            "roughnessFactor": 0.32,
        },
    }
    label_mat = {
        "name": "Label_Wrap_Surface",
        "pbrMetallicRoughness": {
            "baseColorFactor": [0.96, 0.96, 0.96, 1.0],
            "metallicFactor": 0.0,
            "roughnessFactor": 0.28,
        },
    }

    glb_bytes = _pack_glb(
        [
            {"name": "jar_body", "positions": b_pos, "normals": b_norm, "uvs": b_uv, "indices": b_ind, "material_index": 0},
            {"name": "jar_cap", "positions": c_pos, "normals": c_norm, "uvs": c_uv, "indices": c_ind, "material_index": 1},
            {"name": "label_wrap", "positions": l_pos, "normals": l_norm, "uvs": l_uv, "indices": l_ind, "material_index": 2},
        ],
        [body_mat, cap_mat, label_mat],
    )

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "wb") as f:
        f.write(glb_bytes)
    return validate_glb_file(out_path)


def _compute_grid_normals(positions: np.ndarray, indices: np.ndarray) -> np.ndarray:
    normals = np.zeros_like(positions)
    tris = indices.reshape(-1, 3)
    v0 = positions[tris[:, 0]]
    v1 = positions[tris[:, 1]]
    v2 = positions[tris[:, 2]]
    fn = np.cross(v1 - v0, v2 - v0)
    for k in range(3):
        np.add.at(normals, tris[:, k], fn)
    norms = np.linalg.norm(normals, axis=1, keepdims=True)
    norms = np.where(norms < 1e-8, 1.0, norms)
    return (normals / norms).astype(np.float32)


def _build_curved_flexible_sheet(
    w_m: float,
    h_m: float,
    half_depth_m: float,
    side_seal_m: float,
    top_seal_m: float,
    bottom_seal_m: float,
    is_pouch: bool,
    sign_z: float,
    nx: int = 36,
    ny: int = 44,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Builds a 3D filled-volume flexible film surface (front=+1 or back=-1) with heat-seal taper."""
    cols, rows = nx + 1, ny + 1
    positions = np.zeros((rows * cols, 3), dtype=np.float32)
    uvs = np.zeros((rows * cols, 2), dtype=np.float32)

    for iy in range(rows):
        v = iy / ny  # 0=bottom, 1=top
        y = v * h_m
        # Vertical fill envelope: pouches bulge lower (gusset base), sachets bulge symmetrically
        if y < bottom_seal_m or y > (h_m - top_seal_m):
            vy = 0.0
        else:
            t_y = (y - bottom_seal_m) / max(1e-6, h_m - top_seal_m - bottom_seal_m)
            vy = math.sin(math.pi * (t_y ** 0.78 if is_pouch else t_y)) ** 0.85

        for ix in range(cols):
            u = ix / nx  # 0=left, 1=right
            x = (u - 0.5) * w_m
            ax = abs(x)
            limit_x = max(1e-6, w_m * 0.5 - side_seal_m)
            if ax >= limit_x:
                vx = 0.0
            else:
                t_x = ax / limit_x
                vx = math.cos(t_x * math.pi * 0.5) ** 0.75

            z_bulge = half_depth_m * vx * vy + 0.00025  # keep 0.25mm film half-thickness in seals
            idx = iy * cols + ix
            positions[idx, 0] = x
            positions[idx, 1] = y
            positions[idx, 2] = sign_z * z_bulge
            # Front (+Z) maps u left->right; Back (-Z) maps u mirrored so back text reads upright when rotated 180deg
            uvs[idx, 0] = u if sign_z > 0 else (1.0 - u)
            uvs[idx, 1] = 1.0 - v

    indices: List[int] = []
    for iy in range(ny):
        for ix in range(nx):
            a = iy * cols + ix
            b = (iy + 1) * cols + ix
            c = (iy + 1) * cols + (ix + 1)
            d = iy * cols + (ix + 1)
            if sign_z > 0:
                indices.extend([a, d, b, b, d, c])
            else:
                indices.extend([a, b, d, b, c, d])
    idx_arr = np.array(indices, dtype=np.uint32)
    normals = _compute_grid_normals(positions, idx_arr)
    return positions, normals, uvs, idx_arr


def build_flexible_glb(twin: Dict[str, Any], out_path: str) -> Dict[str, Any]:
    """Builds a realistic 3D pouch, sachet, or stick pack GLB 2.0 with independent front & back panels."""
    d = twin["dimensions_mm"]
    mm = 0.001
    w_m = d["overall_width"] * mm
    h_m = d["overall_height"] * mm
    half_depth_m = (d.get("filled_depth", 16.0) * 0.5) * mm
    side_seal_m = d.get("side_seal_width", d.get("centre_seal_width", 5.0)) * mm
    top_seal_m = d.get("top_seal_width", 10.0) * mm
    bottom_seal_m = d.get("bottom_seal_width", 8.0) * mm
    is_pouch = twin["packaging_family"] == "pouch"

    f_pos, f_norm, f_uv, f_ind = _build_curved_flexible_sheet(
        w_m, h_m, half_depth_m, side_seal_m, top_seal_m, bottom_seal_m, is_pouch, sign_z=1.0
    )
    b_pos, b_norm, b_uv, b_ind = _build_curved_flexible_sheet(
        w_m, h_m, half_depth_m, side_seal_m, top_seal_m, bottom_seal_m, is_pouch, sign_z=-1.0
    )

    # Zipper / crimp accent strip (at top seal or zipper position)
    zip_y = (h_m - d.get("zipper_position_from_top", top_seal_m / mm * 0.5) * mm) if is_pouch else (h_m - top_seal_m * 0.5)
    z_h = 0.0022 if is_pouch else 0.0012
    z_pos, z_norm, z_uv, z_ind = _build_curved_flexible_sheet(
        w_m * 0.96, z_h, 0.0012, 0.0, 0.0, 0.0, False, sign_z=1.0, nx=12, ny=2
    )
    z_pos[:, 1] += zip_y - z_h * 0.5

    mat_name = str(twin.get("material", "MATTE_LAMINATED_FILM")).upper()
    is_foil = "FOIL" in mat_name or "METALLIZED" in mat_name
    rough = 0.24 if ("GLOSSY" in mat_name or is_foil) else 0.44
    metal = 0.35 if is_foil else 0.02

    front_mat = {
        "name": "Front_Printable_Panel",
        "pbrMetallicRoughness": {"baseColorFactor": [0.96, 0.96, 0.96, 1.0], "metallicFactor": metal, "roughnessFactor": rough},
    }
    back_mat = {
        "name": "Back_Printable_Panel",
        "pbrMetallicRoughness": {"baseColorFactor": [0.94, 0.95, 0.94, 1.0], "metallicFactor": metal, "roughnessFactor": rough},
    }
    seal_mat = {
        "name": "Heat_Seal_And_Zipper",
        "pbrMetallicRoughness": {"baseColorFactor": [0.85, 0.87, 0.84, 1.0], "metallicFactor": 0.1, "roughnessFactor": 0.48},
    }

    glb_bytes = _pack_glb(
        [
            {"name": "front_panel", "positions": f_pos, "normals": f_norm, "uvs": f_uv, "indices": f_ind, "material_index": 0},
            {"name": "back_panel", "positions": b_pos, "normals": b_norm, "uvs": b_uv, "indices": b_ind, "material_index": 1},
            {"name": "seal_zipper_detail", "positions": z_pos, "normals": z_norm, "uvs": z_uv, "indices": z_ind, "material_index": 2},
        ],
        [front_mat, back_mat, seal_mat],
    )
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "wb") as f:
        f.write(glb_bytes)
    return validate_glb_file(out_path)


def _make_quad_panel(p0: List[float], p1: List[float], p2: List[float], p3: List[float], nrm: List[float]) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Creates a single planar quad (p0=BL, p1=BR, p2=TR, p3=TL) with upright UVs."""
    pos = np.array([p0, p1, p2, p3], dtype=np.float32)
    norm = np.array([nrm, nrm, nrm, nrm], dtype=np.float32)
    uv = np.array([[0.0, 1.0], [1.0, 1.0], [1.0, 0.0], [0.0, 0.0]], dtype=np.float32)
    ind = np.array([0, 1, 2, 0, 2, 3], dtype=np.uint32)
    return pos, norm, uv, ind


def build_carton_glb(twin: Dict[str, Any], out_path: str) -> Dict[str, Any]:
    """Builds a 6-panel folding carton GLB 2.0 with independent UVs per face."""
    d = twin["dimensions_mm"]
    mm = 0.001
    hw = (d["overall_width"] * 0.5) * mm
    hd = (d["overall_depth"] * 0.5) * mm
    h = d["overall_height"] * mm

    panels_spec = [
        ("front_panel", [-hw, 0, hd], [hw, 0, hd], [hw, h, hd], [-hw, h, hd], [0, 0, 1]),
        ("back_panel", [hw, 0, -hd], [-hw, 0, -hd], [-hw, h, -hd], [hw, h, -hd], [0, 0, -1]),
        ("right_panel", [hw, 0, hd], [hw, 0, -hd], [hw, h, -hd], [hw, h, hd], [1, 0, 0]),
        ("left_panel", [-hw, 0, -hd], [-hw, 0, hd], [-hw, h, hd], [-hw, h, -hd], [-1, 0, 0]),
        ("top_panel", [-hw, h, hd], [hw, h, hd], [hw, h, -hd], [-hw, h, -hd], [0, 1, 0]),
        ("bottom_panel", [-hw, 0, -hd], [hw, 0, -hd], [hw, 0, hd], [-hw, 0, hd], [0, -1, 0]),
    ]
    prims = []
    mats = []
    for idx, (name, p0, p1, p2, p3, nrm) in enumerate(panels_spec):
        pos, norm, uv, ind = _make_quad_panel(p0, p1, p2, p3, nrm)
        prims.append({"name": name, "positions": pos, "normals": norm, "uvs": uv, "indices": ind, "material_index": idx})
        mats.append({
            "name": f"Carton_{name}",
            "pbrMetallicRoughness": {"baseColorFactor": [0.95, 0.96, 0.94, 1.0], "metallicFactor": 0.0, "roughnessFactor": 0.58},
        })

    glb_bytes = _pack_glb(prims, mats)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "wb") as f:
        f.write(glb_bytes)
    return validate_glb_file(out_path)


def main() -> None:
    models_root = os.path.join(ROOT_DIR, "static", "models", "packaging")
    built_reports = []
    for twin in COMMERCIAL_DIGITAL_TWINS:
        out_glb = os.path.join(models_root, twin["web_glb_path"])
        fam = twin.get("packaging_family", "jar")
        if fam in ("pouch", "sachet"):
            rep = build_flexible_glb(twin, out_glb)
        elif fam == "box":
            rep = build_carton_glb(twin, out_glb)
        else:
            rep = build_jar_glb(twin, out_glb)
        ext_mm = [round(v * 1000.0, 2) for v in (rep.get("extent_units") or [0, 0, 0])]
        built_reports.append((twin["asset_id"], rep["valid"], ext_mm, rep["size_bytes"]))

    # Also build missing whey_250g.glb (using 250g Pre-Workout 94x87mm profile)
    whey_250g_twin = {
        "asset_id": "jar_250g",
        "material": "HDPE",
        "dimensions_mm": {
            "overall_height": 87.0,
            "body_height": 72.0,
            "max_diameter": 94.0,
            "label_panel_diameter": 93.2,
            "neck_outer_diameter": 82.0,
            "shoulder_height": 9.0,
            "lid_diameter": 87.0,
            "lid_height": 15.0,
            "base_diameter": 89.0,
        },
        "closure_dimensions": {"rib_count": 78},
        "printable_surfaces": {"front_wrap": {"height_mm": 53.0, "seam_gap_mm": 6.0}},
    }
    w250_rep = build_jar_glb(whey_250g_twin, os.path.join(models_root, "whey", "whey_250g.glb"))

    # Rebuild compact Creatine & Pre-workout GLBs at true millimeter scale (fixing legacy 5-6x oversized exports)
    compact_specs = [
        ("creatine/creatine_100g.glb", 65.0, 65.0, 42.0),
        ("creatine/creatine_250g.glb", 85.0, 90.0, 58.0),
        ("creatine/creatine_300g.glb", 90.0, 100.0, 64.0),
        ("creatine/creatine_500g.glb", 105.0, 120.0, 78.0),
        ("preworkout/preworkout_150g.glb", 75.0, 70.0, 44.0),
        ("preworkout/preworkout_300g.glb", 90.0, 95.0, 62.0),
        ("preworkout/preworkout_500g.glb", 105.0, 120.0, 78.0),
    ]
    for rel_path, dia_mm, h_mm, lbl_h_mm in compact_specs:
        cap_h = round(max(12.0, h_mm * 0.16), 1)
        sh_h = round(max(6.0, h_mm * 0.10), 1)
        spec_obj = {
            "asset_id": rel_path,
            "material": "HDPE",
            "dimensions_mm": {
                "overall_height": h_mm,
                "body_height": h_mm - cap_h,
                "max_diameter": dia_mm,
                "label_panel_diameter": dia_mm - 0.8,
                "neck_outer_diameter": round(dia_mm * 0.86, 1),
                "shoulder_height": sh_h,
                "lid_diameter": round(dia_mm * 0.92, 1),
                "lid_height": cap_h,
                "base_diameter": round(dia_mm * 0.94, 1),
            },
            "closure_dimensions": {"rib_count": 72},
            "printable_surfaces": {"front_wrap": {"height_mm": lbl_h_mm, "seam_gap_mm": 6.0}},
        }
        c_rep = build_jar_glb(spec_obj, os.path.join(models_root, rel_path))
        assert c_rep["valid"], f"Failed compact GLB {rel_path}"

    print("Built digital twins:", built_reports)
    print("Built whey_250g.glb valid:", w250_rep["valid"], "size:", w250_rep["size_bytes"])

    all_rep = validate_all_registry_glbs(models_root)
    print(f"GLB Validation Summary: {all_rep['valid_glb_files']}/{all_rep['total_glb_files']} valid")
    if all_rep["invalid_glb_files"] > 0:
        for item in all_rep["files"]:
            if not item.get("valid"):
                print("INVALID GLB:", item)
        sys.exit(1)


if __name__ == "__main__":
    main()
