function decodeHtml(value) {
  return String(value ?? "").replaceAll("&quot;", '"').replaceAll("&#039;", "'").replaceAll("&amp;", "&").replaceAll("&lt;", "<").replaceAll("&gt;", ">");
}

function absoluteImageUrl(value, base = "https://img.douyin123.vip/") {
  return new URL(String(value).replaceAll("\\/", "/"), base).href;
}

export function parseCategory(text) {
  const value = JSON.parse(text);
  if (!Array.isArray(value)) throw new Error("Category response must be an array");
  return value.map((item) => ({ id: String(item.id), name: String(item.bookname ?? "").trim() }));
}

export function extractPanLinks(documentInfo) {
  const text = String(documentInfo ?? "").replaceAll("\\/", "/");
  const matches = [...text.matchAll(/https:\/\/pan\.baidu\.com\/s\/[A-Za-z0-9_-]+(?:\?[^\s<>"']*)?/g)];
  const links = [];
  for (const match of matches) {
    const url = new URL(match[0].replace(/[，。；;、）)\]】]+$/g, ""));
    if (!url.searchParams.get("pwd")) {
      const nearby = text.slice(match.index + match[0].length, match.index + match[0].length + 100);
      const code = nearby.match(/(?:提取码|密码)\s*[:：]?\s*([A-Za-z0-9]{4})/i)?.[1];
      if (code) url.searchParams.set("pwd", code);
    }
    links.push(url.href);
  }
  return [...new Set(links)];
}

export function extractDisplayImages(lesson, imageBase) {
  const items = [];
  if (lesson.images) items.push({ type: "封面", source: absoluteImageUrl(lesson.images, imageBase) });
  const html = decodeHtml(lesson.descript);
  for (const match of html.matchAll(/<img\b[^>]*?\bsrc=["']([^"']+)["']/gi)) items.push({ type: "详情图", source: absoluteImageUrl(match[1], imageBase) });
  return [...new Map(items.map((item) => [item.source, item])).values()];
}

export function parseLesson(html, sourceUrl, imageBase = "https://img.douyin123.vip/") {
  const match = String(html).match(/\blesson:\s*(\{[\s\S]*?\}),\s*\r?\n\s*lesson_page:/);
  if (!match) throw new Error("Lesson object not found");
  const lesson = JSON.parse(match[1]);
  return { id: String(lesson.id ?? ""), name: String(lesson.bookname ?? "").trim(), source: sourceUrl, panLinks: extractPanLinks(lesson.document_info), images: extractDisplayImages(lesson, imageBase) };
}

