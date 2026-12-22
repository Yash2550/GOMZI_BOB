"""
GOMZI BOB PRO V26.0 — Universal 2D Affine Coordinate Engine.

Single authoritative matrix-based coordinate engine bridging source image pixels,
PDF points, SVG user units, physical millimetres, canvas, and viewport coordinates.
Never derives document coordinates solely from browser zoom.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, List, Tuple

MM_PER_INCH = 25.4
PT_PER_INCH = 72.0


def mm_to_px(mm: float, dpi: float = 300.0) -> float:
    return (float(mm) * float(dpi)) / MM_PER_INCH


def px_to_mm(px: float, dpi: float = 300.0) -> float:
    if dpi <= 0:
        raise ValueError("dpi must be positive")
    return (float(px) * MM_PER_INCH) / float(dpi)


def mm_to_pt(mm: float) -> float:
    return (float(mm) * PT_PER_INCH) / MM_PER_INCH


def pt_to_mm(pt: float) -> float:
    return (float(pt) * MM_PER_INCH) / PT_PER_INCH


@dataclass(frozen=True)
class Transform2D:
    """
    2D affine matrix in SVG/CSS/Canvas convention:
      [ a  c  e ]
      [ b  d  f ]
      [ 0  0  1 ]
    """

    a: float = 1.0
    b: float = 0.0
    c: float = 0.0
    d: float = 1.0
    e: float = 0.0
    f: float = 0.0

    @classmethod
    def identity(cls) -> "Transform2D":
        return cls()

    @classmethod
    def translate(cls, tx: float, ty: float) -> "Transform2D":
        return cls(1.0, 0.0, 0.0, 1.0, float(tx), float(ty))

    @classmethod
    def scale(cls, sx: float, sy: float | None = None) -> "Transform2D":
        s_y = float(sx if sy is None else sy)
        return cls(float(sx), 0.0, 0.0, s_y, 0.0, 0.0)

    @classmethod
    def rotate_deg(cls, angle_deg: float) -> "Transform2D":
        rad = math.radians(float(angle_deg))
        cos_a = math.cos(rad)
        sin_a = math.sin(rad)
        return cls(cos_a, sin_a, -sin_a, cos_a, 0.0, 0.0)

    @classmethod
    def skew_deg(cls, ax_deg: float = 0.0, ay_deg: float = 0.0) -> "Transform2D":
        return cls(
            1.0,
            math.tan(math.radians(float(ay_deg))),
            math.tan(math.radians(float(ax_deg))),
            1.0,
            0.0,
            0.0,
        )

    @classmethod
    def reflect_x(cls) -> "Transform2D":
        return cls(-1.0, 0.0, 0.0, 1.0, 0.0, 0.0)

    def compose(self, other: "Transform2D") -> "Transform2D":
        """Return `self * other` (applies `other` first, then `self`)."""
        return Transform2D(
            a=self.a * other.a + self.c * other.b,
            b=self.b * other.a + self.d * other.b,
            c=self.a * other.c + self.c * other.d,
            d=self.b * other.c + self.d * other.d,
            e=self.a * other.e + self.c * other.f + self.e,
            f=self.b * other.e + self.d * other.f + self.f,
        )

    def determinant(self) -> float:
        return self.a * self.d - self.b * self.c

    def inverse(self) -> "Transform2D":
        det = self.determinant()
        if abs(det) < 1e-12:
            raise ValueError(f"Singular transform matrix cannot be inverted (det={det})")
        inv_det = 1.0 / det
        return Transform2D(
            a=self.d * inv_det,
            b=-self.b * inv_det,
            c=-self.c * inv_det,
            d=self.a * inv_det,
            e=(self.c * self.f - self.d * self.e) * inv_det,
            f=(self.b * self.e - self.a * self.f) * inv_det,
        )

    def forward(self, x: float, y: float) -> Tuple[float, float]:
        return (self.a * x + self.c * y + self.e, self.b * x + self.d * y + self.f)

    def map_points(self, points: Iterable[Tuple[float, float]]) -> List[Tuple[float, float]]:
        return [self.forward(px, py) for px, py in points]
