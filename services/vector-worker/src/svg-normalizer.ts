import { VectorSceneStats } from "./types";

const CONTROL_CHARS_RE = /[\x00-\x08\x0B\x0C\x0E-\x1F]/g;

export function normalizeSvgDocument(
  rawSvg: string,
  widthMm = 160,
  heightMm = 65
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

  const vbMatch = svg.match(/viewBox\s*=\s*["']([^"']+)["']/i);
  const viewBox = vbMatch ? vbMatch[1].trim() : `0 0 ${Math.round(widthMm * 10)} ${Math.round(heightMm * 10)}`;

  const countTag = (tag: string): number => {
    const m = svg.match(new RegExp(`<${tag}\\b`, "gi"));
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
  const hasUnsupportedEffects = /<(filter|feGaussianBlur|feDropShadow|meshGradient|pattern)\b/i.test(svg);

  if (hasUnsupportedEffects) {
    warnings.push("SVG contains complex filters/patterns/mesh gradients; hybrid protected rendering recommended.");
  }

  const layerNames: string[] = [];
  const layerRe = /<g\b[^>]*\bid\s*=\s*["']([^"']+)["']/gi;
  let lm: RegExpExecArray | null;
  while ((lm = layerRe.exec(svg)) !== null) {
    if (lm[1] && !layerNames.includes(lm[1])) {
      layerNames.push(lm[1]);
    }
  }

  return {
    normalizedSvg: svg,
    viewBox,
    widthMm,
    heightMm,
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
