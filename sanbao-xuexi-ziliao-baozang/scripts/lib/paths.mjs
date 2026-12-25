import path from "node:path";
import { pathToFileURL } from "node:url";

export function safeSegment(value) {
  if (typeof value !== "string" || !value.trim() || value === "." || value === "..") throw new Error("Invalid path segment");
  let result = value.replace(/[<>:"/\\|?*\u0000-\u001f]/g, "_").replace(/[. ]+$/g, "_");
  if (/^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)/i.test(result)) result = `_${result}`;
  return result;
}

export function directoryFor(root, parts, registry = new Map()) {
  if (!Array.isArray(parts) || !parts.length) throw new Error("Path parts are required");
  for (let index = 1; index <= parts.length; index++) {
    const logical = parts.slice(0, index);
    const physical = path.resolve(root, ...logical.map(safeSegment));
    const key = physical.toLocaleLowerCase("en-US");
    const original = JSON.stringify(logical);
    if (registry.has(key) && registry.get(key) !== original) throw new Error(`Directory collision: ${physical}`);
    registry.set(key, original);
  }
  return path.resolve(root, ...parts.map(safeSegment));
}

export function fileUrl(localPath) {
  return pathToFileURL(path.resolve(localPath)).href;
}

