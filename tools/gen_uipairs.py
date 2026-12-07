# -*- coding: utf-8 -*-
"""Generate UI_PAIRS for docs/design/entry-page.html from OpenCC-HainingWu.

Usage:
    python tools/gen_uipairs.py [path/to/hn-dicts.json]

Walks the same text nodes the page's toTrad() walks at runtime (same exclusion
rules: zh-t / zh-s / mapsec / demo-bar / fmap classes and data-no-ui), runs
the s2hn dict (longest-match-first, phrase before character) over them, and
rewrites the UI_PAIRS block in the page with every key actually used.
Identity mappings (key == value) are dropped.

Dict source: OpenCC-HainingWu dist/hn-dicts.json (build with that repo's
`python tools/export_web_dict.py`), matching the mainland-standard
traditional glyphs per the Haining Wu revision scheme.
"""
import io, json, re, sys
from html.parser import HTMLParser

PAGE = "docs/design/entry-page.html"
DICTS = sys.argv[1] if len(sys.argv) > 1 else "../OpenCC-HainingWu/dist/hn-dicts.json"

VOID = {"br", "img", "input", "hr", "meta", "link", "col", "area", "base", "embed", "source", "track", "wbr"}
EXCL = {"zh-t", "zh-s", "mapsec", "demo-bar", "fmap"}


class Walker(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.texts = []
        self.stack = []

    def handle_starttag(self, tag, attrs):
        dd = dict(attrs)
        cls = set((dd.get("class") or "").split())
        prev = self.stack[-1] if self.stack else False
        now = prev or tag in ("script", "style") or bool(cls & EXCL) or ("data-no-ui" in dd)
        if tag not in VOID:
            self.stack.append(now)

    def handle_endtag(self, tag):
        if tag not in VOID and self.stack:
            self.stack.pop()

    def handle_data(self, data):
        if self.stack and self.stack[-1]:
            return
        if re.search(r"[\u4e00-\u9fff]", data):
            self.texts.append(data)


def main():
    m = json.load(io.open(DICTS, encoding="utf-8"))["s2hn"]
    maxlen = max(len(k) for k in m)
    w = Walker()
    w.feed(io.open(PAGE, encoding="utf-8").read())
    w.close()

    used = {}
    for t in w.texts:
        i = 0
        while i < len(t):
            for L in range(min(maxlen, len(t) - i), 0, -1):
                k = t[i:i + L]
                if k in m:
                    if k != m[k]:
                        used[k] = m[k]
                    i += L
                    break
            else:
                i += 1

    keys = sorted(used, key=lambda k: (-len(k), k))
    lines = ["var UI_PAIRS = ["]
    for k in keys:
        lines.append("  [%s,%s]," % (json.dumps(k, ensure_ascii=False), json.dumps(used[k], ensure_ascii=False)))
    lines.append("];")
    new_block = "\n".join(lines)

    src = io.open(PAGE, encoding="utf-8").read()
    new_src, n = re.subn(r"var UI_PAIRS = \[.*?\n\];", lambda _: new_block, src, count=1, flags=re.S)
    if n != 1:
        sys.exit("UI_PAIRS block not found in " + PAGE)
    new_src = new_src.replace(
        "// 词表由 OpenCC-HainingWu（大陆标准繁体 · 海宁吴语修订）s2hn 生成",
        "// 词表由 OpenCC-HainingWu（大陆标准繁体 · 海宁吴语修订）s2hn 生成"
        "（python tools/gen_uipairs.py）"
    ) if "// 词表由 OpenCC-HainingWu" in new_src else new_src.replace(
        "// 原文缓存在 uiNodes 里，每次从原文重新转，避免反复替换叠字。",
        "// 原文缓存在 uiNodes 里，每次从原文重新转，避免反复替换叠字。\n"
        "// 词表由 OpenCC-HainingWu（大陆标准繁体 · 海宁吴语修订）s2hn 自动生成："
        "python tools/gen_uipairs.py，范围为本页实际用到的字词，恒等映射已剔除。"
    )
    io.open(PAGE, "w", encoding="utf-8", newline="\n").write(new_src)
    print("OK pairs=%d text_nodes=%d" % (len(keys), len(w.texts)))


if __name__ == "__main__":
    main()
