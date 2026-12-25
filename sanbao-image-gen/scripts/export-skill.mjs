#!/usr/bin/env node
import fs from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const publicFiles = [
  ".gitignore", "SKILL.md", "README.md", "agents/openai.yaml",
  "config/.env.example", "config/extend.example.md", "references/api-models.md",
  "references/execution-config.md", "references/setup.md",
  "scripts/gpt-image2.mjs", "scripts/gpt-image2.test.mjs", "scripts/gpt-image.mjs",
  "scripts/banana-image.mjs", "scripts/model-capabilities.mjs", "scripts/image-info.mjs",
  "scripts/info-summary.mjs", "scripts/request-controls.mjs", "scripts/export-skill.mjs",
];

async function main() {
  const args = process.argv.slice(2);
  if (args.length !== 2 || args[0] !== "--out-dir" || !args[1].trim()) {
    throw new Error("用法：node scripts/export-skill.mjs --out-dir <技能目录之外的全新目录>");
  }
  const output = path.resolve(args[1]);
  const relative = path.relative(root, output);
  const reverse = path.relative(output, root);
  const inside = (value) => value === "" || (!value.startsWith(`..${path.sep}`) && value !== ".." && !path.isAbsolute(value));
  if (inside(relative) || inside(reverse)) throw new Error("发布目录不能在技能目录内，也不能是其上级目录");
  for (const name of publicFiles) await fs.access(path.join(root, name));
  // Require a new folder, so exports cannot merge with older private files.
  await fs.mkdir(output);
  for (const name of publicFiles) {
    const destination = path.join(output, name);
    await fs.mkdir(path.dirname(destination), { recursive: true });
    await fs.copyFile(path.join(root, name), destination);
  }
  console.log(JSON.stringify({ directory: output, files: publicFiles, templates_only: true }, null, 2));
}

main().catch((error) => { console.error(error.message); process.exitCode = 1; });
