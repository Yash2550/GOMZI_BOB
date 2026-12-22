export interface WorkerInput {
  jobId: string;
  svgText: string;
  widthMm?: number;
  heightMm?: number;
}

export interface VectorSceneStats {
  totalElements: number;
  pathCount: number;
  shapeCount: number;
  textCount: number;
  imageCount: number;
  groupCount: number;
  gradientCount: number;
  clipPathCount: number;
  hasUnsupportedEffects: boolean;
}

export interface WorkerOutput {
  success: boolean;
  jobId: string;
  normalizedSvg: string;
  viewBox: string;
  widthMm: number;
  heightMm: number;
  stats: VectorSceneStats;
  layerNames: string[];
  warnings: string[];
}
