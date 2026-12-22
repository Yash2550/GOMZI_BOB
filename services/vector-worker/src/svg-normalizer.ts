import { VectorSceneStats } from "./types";

const CONTROL_CHARS_RE = /[\x00-\x08\x0B\x0C\x0E-\x1F]/g;

const UNIT_TO_MM: Record<string, number> = {
  mm: 1,
  cm: 10,
  in: 25.4,
  pt: 25.4 / 72,
  pc: 25.4 / 6,
  px: 25.4 / 96,
};

function parseSvgLengthToMm(raw: string | undefined): number | null {
  if (!raw) return null;
  const m = raw.trim().match(/^([0-9]*\.?[0-9]+)\s*(mm|cm|in|pt|pc|px)?$/i);
  if (!m) return null;
  const val = Number(m[1]);
  if (!Number.isFinite(val) || val <= 0) return null;
  const unit = (m[2] || "px").toLowerCase();
  return Math.round(val * (UNIT_TO_MM[unit] ?? UNIT_TO_MM.px) * 100) / 100;
}

export function normalizeSvgDocument(
  rawSvg: string,
  widthMm?: number,
  heightMm?: number
): {
  normalizedSvg: string;
  viewBox: string;
  widthMm: number;
  heightMm: number;
  stats: VectorSceneStats;
  layerNames: string[];
  warnings: string[];
} {
  const warnings: string[] = [];
  let svg = (rawSvg || "").replace(CONTROL_CHARS_RE, "").replace(/^\uFEFF/, "").trim();
  const firstLt = svg.indexOf("<");
  if (firstLt > 0) {
    svg = svg.slice(firstLt);
  }
  if (!svg.includes("<svg")) {
    throw new Error("Input does not contain a valid <svg> root element.");
  }

  // V21 VECTOR-02: Derive physical dimensions from the <svg> root width/height/viewBox
  // before falling back to caller defaults, rather than forcing 160x65 mm.
  const rootTagMatch = svg.match(/<svg\b[^>]*>/i);
  const rootTag = rootTagMatch ? rootTagMatch[0] : "";
  const attrW = rootTag.match(/\bwidth\s*=\s*["']([^"']+)["']/i)?.[1];
  const attrH = rootTag.match(/\bheight\s*=\s*["']([^"']+)["']/i)?.[1];
  const vbMatch = rootTag.match(/\bviewBox\s*=\s*["']([^"']+)["']/i);
  const parsedVb = vbMatch ? vbMatch[1].trim().split(/[\s,]+/).map(Number) : [];
  const vbW = parsedVb.length === 4 && Number.isFinite(parsedVb[2]) && parsedVb[2] > 0 ? parsedVb[2] : null;
  const vbH = parsedVb.length === 4 && Number.isFinite(parsedVb[3]) && parsedVb[3] > 0 ? parsedVb[3] : null;

  let resolvedW = Number.isFinite(widthMm) && (widthMm as number) > 0 ? (widthMm as number) : parseSvgLengthToMm(attrW);
  let resolvedH = Number.isFinite(heightMm) && (heightMm as number) > 0 ? (heightMm as number) : parseSvgLengthToMm(attrH);
  if ((!resolvedW || !resolvedH) && vbW && vbH) {
    resolvedW = resolvedW ?? Math.round(vbW * UNIT_TO_MM.px * 100) / 100;
    resolvedH = resolvedH ?? Math.round(vbH * UNIT_TO_MM.px * 100) / 100;
  }
  if (!resolvedW || !resolvedH) {
    warnings.push("SVG missing explicit physical dimensions; defaulted to 160x65 mm.");
    resolvedW = resolvedW ?? 160;
    resolvedH = resolvedH ?? 65;
  }
  const viewBox = vbMatch ? vbMatch[1].trim() : `0 0 ${Math.round(resolvedW * 10)} ${Math.round(resolvedH * 10)}`;

  // V21 VECTOR-01: Strip comments and CDATA sections before element counting
  // so commented-out tags or embedded script/style payloads do not inflate stats.
  const scanSvg = svg
    .replace(/<!--[\s\S]*?-->/g, "")
    .replace(/<!\[CDATA\[[\s\S]*?\]\]>/g, "")
    .replace(/<(script|style)\b[\s\S]*?<\/\1>/gi, "");

  const countTag = (tag: string): number => {
    const m = scanSvg.match(new RegExp(`<${tag}(?=[\\s/>])`, "gi"));
    return m ? m.length : 0;
  };

  const pathCount = countTag("path");
  const shapeCount =
    countTag("rect") +
    countTag("circle") +
    countTag("ellipse") +
    countTag("polygon") +
    countTag("polyline") +
    countTag("line");
  const textCount = countTag("text") + countTag("tspan");
  const imageCount = countTag("image");
  const groupCount = countTag("g");
  const gradientCount = countTag("linearGradient") + countTag("radialGradient");
  const clipPathCount = countTag("clipPath") + countTag("mask");
  const hasUnsupportedEffects = /<(filter|feGaussianBlur|feDropShadow|meshGradient|pattern)(?=[\s/>])/i.test(scanSvg);

  if (hasUnsupportedEffects) {
    warnings.push("SVG contains complex filters/patterns/mesh gradients; hybrid protected rendering recommended.");
  }

  const layerNames: string[] = [];
  const layerRe = /<g\b[^>]*\bid\s*=\s*["']([^"']+)["']/gi;
  let lm: RegExpExecArray | null;
  while ((lm = layerRe.exec(scanSvg)) !== null) {
    if (lm[1] && !layerNames.includes(lm[1])) {
      layerNames.push(lm[1]);
    }
  }

  return {
    normalizedSvg: svg,
    viewBox,
    widthMm: resolvedW,
    heightMm: resolvedH,
    stats: {
      totalElements: pathCount + shapeCount + textCount + imageCount,
      pathCount,
      shapeCount,
      textCount,
      imageCount,
      groupCount,
      gradientCount,
      clipPathCount,
      hasUnsupportedEffects,
    },
    layerNames,
    warnings,
  };
}
