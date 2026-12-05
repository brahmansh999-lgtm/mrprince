// Collects the files the website needs into dist/, keeping the same relative layout as the project
// (the viewer loads ../out/*.glb and ../build/FACADE_*.glb). Run: npm run build   (Vercel runs this).
// The Python pipeline is NOT run here: commit fresh outputs after `python run.py`.
import { cpSync, existsSync, mkdirSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const DIST = join(ROOT, "dist");
// empty dist/ (retries: OneDrive / a running preview server can briefly lock files on Windows)
mkdirSync(DIST, { recursive: true });
for (const f of readdirSync(DIST)) rmSync(join(DIST, f), { recursive: true, force: true, maxRetries: 5, retryDelay: 300 });

const copy = rel => {
  const src = join(ROOT, rel);
  if (!existsSync(src)) { console.warn("  skip (missing):", rel); return; }
  cpSync(src, join(DIST, rel), { recursive: true });
  console.log("  +", rel);
};

copy("viewer");
copy("out/Prince_Residence.glb");
copy("out/Prince_Residence.3dm");
copy("out/Prince_Residence_checks.zip");
for (const f of readdirSync(join(ROOT, "build"))) if (/^FACADE_[A-Z]\.glb$/.test(f)) copy("build/" + f);
copy("checks/CHECKS.md");
copy("ASSUMPTIONS.md");
copy("FACADE_ASSUMPTIONS.md");

// site root -> viewer
writeFileSync(join(DIST, "index.html"),
  `<!DOCTYPE html><meta charset="utf-8"><title>Prince Residence</title>
<meta http-equiv="refresh" content="0; url=viewer/"><link rel="canonical" href="viewer/">
<link rel="icon" href="viewer/icons/icon-192.png">
<a href="viewer/">Open the Prince Residence viewer</a>\n`);
console.log("dist/ ready");
