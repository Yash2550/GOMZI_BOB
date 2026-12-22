import * as fs from "fs";
import { normalizeSvgDocument } from "./svg-normalizer";
import { WorkerInput, WorkerOutput } from "./types";

function main(): void {
  const raw = fs.readFileSync(0, "utf8");
  const input: WorkerInput = JSON.parse(raw);
  const res = normalizeSvgDocument(
    input.svgText,
    input.widthMm ?? 160,
    input.heightMm ?? 65
  );
  const out: WorkerOutput = {
    success: true,
    jobId: input.jobId || "worker_job",
    ...res,
  };
  process.stdout.write(JSON.stringify(out));
}

try {
  main();
} catch (err: unknown) {
  const msg = err instanceof Error ? err.message : String(err);
  process.stderr.write(JSON.stringify({ success: false, error: msg }));
  process.exit(1);
}
