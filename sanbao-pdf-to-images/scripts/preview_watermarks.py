#!/usr/bin/env python3
"""Create a local visual comparison using a sample page, without editing it."""

import argparse
import base64
from html import escape
from io import BytesIO
from pathlib import Path
import sys

from PIL import Image, ImageDraw, ImageFont

from watermark import TextWatermark, find_font


MODES = (
    ("B", "bottom-right", "右下角", "保持原图尺寸，这张卡片右下角有内容，可能遮挡。"),
    ("C", "diagonal", "中央斜向", "横跨页面中央，标记更明显，但会经过正文。"),
    ("D", "tile", "淡色平铺 · 3 处 · 默认", "在上、中、下方居中各放一处，保持原有字号和淡度。"),
)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--text", default="\u6c34\u5370\u793a\u4f8b")
    args = parser.parse_args()
    output = args.output.expanduser().resolve()
    planned = [
        output / name
        for name in [*(mode[1] + ".png" for mode in MODES), "comparison.png", "index.html"]
    ]
    if any(path.exists() for path in planned):
        parser.error("Preview files already exist; choose a new --output directory.")
    font_path = find_font(None, args.text + "淡色平铺默认")
    output.mkdir(parents=True, exist_ok=True)
    cards = []
    thumb_width = 460
    header_height = 92
    gap = 20
    thumbnails = []
    with Image.open(args.image) as source:
        for letter, mode, title, description in MODES:
            marked = TextWatermark(args.text, position=mode).render(source)
            marked.save(output / f"{mode}.png")
            thumbnail = marked.copy()
            thumbnail.thumbnail((thumb_width, 680), Image.Resampling.LANCZOS)
            thumbnails.append((letter, title, thumbnail))
            web_image = marked.copy()
            web_image.thumbnail((900, 1400), Image.Resampling.LANCZOS)
            buffer = BytesIO()
            web_image.save(buffer, format="PNG")
            data = base64.b64encode(buffer.getvalue()).decode("ascii")
            label = f"{letter} · {title}"
            cards.append(
                '<article><div class="label"><h2>' + escape(label) + "</h2>"
                + '<button type="button" data-pick="' + escape(letter)
                + '" aria-label="选择' + escape(label) + '">选择此位置</button></div>'
                + "<p>" + escape(description) + "</p>"
                + '<img tabindex="0" src="data:image/png;base64,' + data
                + '" alt="' + escape(label) + '"></article>'
            )
            marked.close()
            web_image.close()
    row_height = max(item[2].height for item in thumbnails) + header_height
    board = Image.new(
        "RGB", (thumb_width * 3 + gap * 4, row_height + gap * 2), "#eef1f3",
    )
    draw = ImageDraw.Draw(board)
    label_font = ImageFont.truetype(font_path, 23)
    note_font = ImageFont.truetype(font_path, 17)
    for index, (letter, title, thumbnail) in enumerate(thumbnails):
        x = gap + index * (thumb_width + gap)
        y = gap
        draw.text((x, y + 10), f"{letter}  {title}", fill="#151719", font=label_font)
        draw.text((x, y + 48), f"示例文字：{args.text}", fill="#535b60", font=note_font)
        board.paste(thumbnail, (x + (thumb_width - thumbnail.width) // 2, y + header_height))
        thumbnail.close()
    board.save(output / "comparison.png")
    html = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>水印位置对比</title><style>
*{box-sizing:border-box}body{margin:0;padding:28px;background:#f4f6f7;color:#171b1e;
font:15px/1.6 "Microsoft YaHei",system-ui,sans-serif;letter-spacing:0}
main{max-width:1600px;margin:auto}h1{font-size:26px;margin:0 0 8px}
.intro{margin:0 0 24px;color:#535b60}.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:18px}
article{min-width:0;background:white;border:1px solid #d9dfe2;border-radius:6px;padding:12px}
.label{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
h2{font-size:16px;margin:0}article p{color:#535b60;font-size:13px;min-height:44px;margin:8px 0 12px}
button{font:inherit;font-size:13px;padding:5px 10px;background:#fff;border:1px solid #9ba7ac;
border-radius:4px;cursor:pointer}button:hover{background:#e4f2ec;border-color:#398066}
article img{width:100%;height:auto;display:block;cursor:zoom-in}
dialog{border:0;padding:12px;max-width:94vw;max-height:96vh;background:white;border-radius:6px}
dialog::backdrop{background:#0009}dialog img{display:block;max-width:88vw;max-height:86vh;object-fit:contain}
dialog button{display:block;margin:0 0 8px auto}#selection{min-height:26px;margin:18px 0 0;color:#245d47}
@media(max-width:1100px){.grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:560px){body{padding:16px}.grid{grid-template-columns:1fr}h1{font-size:23px}}
</style></head><body><main><h1>水印放在哪里？</h1>
<p class="intro">提供 B、C、D 三种样式，默认 D：淡色水印 3 处。三种均保持图片尺寸。以下仅为位置预览，源图片保持原样。</p>
<div class="grid">""" + "".join(cards) + """</div><p id="selection" role="status"></p></main>
<dialog><button type="button" id="close" aria-label="关闭预览">关闭 ×</button><img alt=""></dialog>
<script>
const modal=document.querySelector('dialog'),large=modal.querySelector('img');
for(const image of document.querySelectorAll('article img')){
 const show=()=>{large.src=image.src;large.alt=image.alt;modal.showModal()};
 image.onclick=show;image.onkeydown=e=>{if(e.key==='Enter')show()};
}
document.getElementById('close').onclick=()=>modal.close();
modal.onclick=e=>{if(e.target===modal)modal.close()};
for(const button of document.querySelectorAll('[data-pick]')){
 button.onclick=async()=>{
  const choice=button.dataset.pick;
  document.getElementById('selection').textContent='已选 '+choice+'。请在聊天中告诉我水印文字。';
  try{await navigator.clipboard.writeText('我选 '+choice+'，水印文字是：')}catch{}
 };
}
</script></body></html>
"""
    (output / "index.html").write_text(html, encoding="utf-8")
    print(f"PREVIEW={output / 'index.html'}")
    print(f"COMPARISON={output / 'comparison.png'}")


if __name__ == "__main__":
    main()
