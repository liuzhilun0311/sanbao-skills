"""Shared Markdown parsing, permitted layout changes and text accounting."""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess

from document_layout import caption_after, normalize_layout, text_of


def module_entry(name, node=None):
    override = os.environ.get("SANBAO_" + name.upper())
    if override:
        return str(Path(override).expanduser().resolve())
    node = node or os.environ.get("SANBAO_NODE") or shutil.which("node") or "node"
    bases = [str(Path.cwd()), str(Path(__file__).resolve().parents[1])]
    script = ("import {createRequire} from 'node:module'; import path from 'node:path';"
              "const bases=" + json.dumps(bases) + "; let found=false;"
              "for(const base of bases){try{console.log(createRequire(path.join(base,'package.json')).resolve("
              + json.dumps(name) + "));found=true;break;}catch{}}if(!found)process.exit(1);")
    try:
        return subprocess.check_output([node, "--input-type=module", "--eval", script],
                                       encoding="utf-8", stderr=subprocess.DEVNULL, timeout=10).strip()
    except (OSError, subprocess.SubprocessError):
        return name


def runtime_paths():
    node = os.environ.get("SANBAO_NODE") or shutil.which("node") or "node"
    return node, module_entry("marked", node)


def parse(path, node=None, marked=None):
    default_node, default_marked = runtime_paths()
    node, marked = node or default_node, marked or default_marked
    module = Path(marked).resolve(strict=True).as_uri()
    script = ("import fs from 'node:fs';"
              f"import {{marked}} from {json.dumps(module)};"
              "console.log(JSON.stringify(marked.lexer(fs.readFileSync(process.argv[1],'utf8'))));")
    return json.loads(subprocess.check_output(
        [node, "--input-type=module", "--eval", script, str(Path(path).resolve())],
        encoding="utf-8", timeout=30))


def compact(text):
    return "".join(text.split())


def exported_ast_text(ast):
    """Match the existing exporter's list labels and nested-block order."""
    pieces = []
    for block in ast:
        kind = block["type"]
        if kind in ("space", "hr"):
            continue
        if kind == "code":
            pieces.append(block["text"])
        elif kind == "table":
            pieces.extend(text_of(cell["tokens"]) for row in [block["header"], *block["rows"]]
                          for cell in row)
        elif kind == "list":
            for index, item in enumerate(block["items"]):
                label = str(block.get("start", 1) + index) + "." if block["ordered"] else "\u2022"
                pieces.append(label + " ")
                simple = [b for b in item["tokens"] if b["type"] in ("text", "paragraph")]
                nested = [b for b in item["tokens"] if b["type"] not in ("text", "paragraph")]
                pieces.append(exported_ast_text(simple))
                pieces.append(exported_ast_text(nested))
        elif kind == "blockquote":
            pieces.append(exported_ast_text(block["tokens"]))
        elif kind in ("heading", "paragraph", "text"):
            pieces.append(text_of(block.get("tokens", [])) if "tokens" in block else block.get("text", ""))
        else:
            raise ValueError("Unsupported Markdown block: " + kind)
    return "".join(pieces)


def expected_text(draft, task_name, record):
    ast = parse(draft)
    # Historical exports without this field used the original draft title/captions.
    if "layout_changes" in record:
        ast, _ = normalize_layout(ast, task_name, record.get("number_sections", False))
    return compact(exported_ast_text(ast))


def measure(ast, variant=None):
    captions, formulas, code, body = set(), [], [], []
    for index, block in enumerate(ast):
        tokens = block.get("tokens", [])
        if block["type"] in ("paragraph", "text") and any(t["type"] == "image" for t in tokens):
            following = caption_after(ast, index)
            if following is not None:
                captions.add(following)
    references = False

    def visit(blocks):
        for block in blocks:
            kind = block["type"]
            if kind == "code":
                code.append(block["text"])
            elif kind in ("paragraph", "text"):
                text = text_of(block.get("tokens", []))
                tokens = [t for t in block.get("tokens", []) if t.get("text", "").strip()]
                standalone_code = len(tokens) == 1 and tokens[0]["type"] == "codespan"
                plain_equation = not re.search(r"[\u4e00-\u9fff。！？]", text)
                if (standalone_code or plain_equation) and re.search(r"=|∫|Σ|≈|≤|≥", text):
                    formulas.append(text)
                else:
                    body.append(text)
            elif kind in ("list", "blockquote"):
                for item in block["items"] if kind == "list" else [{"tokens": block["tokens"]}]:
                    visit(item["tokens"])
            elif kind == "table":
                body.extend(text_of(cell["tokens"]) for row in [block["header"], *block["rows"]]
                            for cell in row)
    for index, block in enumerate(ast):
        if block["type"] == "heading":
            if re.search(r"(?:^|\s)(?:参考资料|参考文献|References)\s*$", text_of(block["tokens"]), re.I):
                references = True
            continue
        if index not in captions and not references:
            visit([block])
    count = len(compact("".join(body)))
    return {"body_characters": count, "formula_characters": len(compact("".join(formulas))),
            "code_characters": len(compact("".join(code))), "target": None,
            "within_target": True, "length_policy": "content_driven",
            "method": "Markdown AST; headings/captions/reference sections/code/standalone equations excluded"}
