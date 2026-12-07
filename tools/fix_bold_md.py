# -*- coding: utf-8 -*-
"""Fix GitHub-flavored-markdown bold delimiters that fail to render when a **
run has a CJK letter on one side and fullwidth punctuation on the other
(e.g. 布并**《书名》**初稿). Repo docs only; reference/ history untouched.

Fix rules per failing pair:
  - bold segment wrapped in 《...》  -> move brackets outside: X《**seg**》Y
  - otherwise -> insert a half-width space on the failing outer side
"""
import io, re, glob

FW = set('，。、；：！？（）「」『』《》〈〉“”‘’〔〕【】—…·')
import string as _string
PUNCT = FW | set(_string.punctuation)
CJK = lambda c: '\u4e00' <= c <= '\u9fff'
LETTER = lambda c: CJK(c) or c.isalnum()


def fix_line(line):
    runs = [m.start() for m in re.finditer(r'\*\*', line)]
    if len(runs) < 2 or len(runs) % 2 != 0:
        return line, 0
    pairs = [(runs[i], runs[i + 1]) for i in range(0, len(runs), 2)]
    changed = False
    # process from last pair to first so offsets stay valid
    for a, b in reversed(pairs):
        if b - a == 2:  # empty bold
            continue
        pre = line[a - 1] if a > 0 else ''
        post = line[b + 2] if b + 2 < len(line) else ''
        seg = line[a + 2:b]
        # failing opener: CJK letter before, fullwidth punct after **
        op_fail = a > 0 and CJK(pre) and (seg and seg[0] in PUNCT)
        # failing closer: fullwidth punct before **, CJK letter after
        cl_fail = b + 2 < len(line) and seg and seg[-1] in PUNCT and LETTER(post)
        if not (op_fail or cl_fail):
            continue
        if op_fail and cl_fail and seg.startswith('《') and seg.endswith('》'):
            # X**《seg》**Y  ->  X《**seg**》Y
            inner = seg[1:-1]
            line = line[:a] + '《**' + inner + '**》' + line[b + 2:]
        else:
            # only insert a space on the side that actually fails
            line = ((' ' if op_fail else '') + line[a:b + 2] + (' ' if cl_fail else '')).join(
                [line[:a], line[b + 2:]])
        changed = True
    return line, (1 if changed else 0)


def main():
    files = [f for f in glob.glob('**/*.md', recursive=True)
             if '.git' not in f and not f.startswith('docs/reference')]
    total = 0
    for f in files:
        lines = io.open(f, encoding='utf-8').read().splitlines(keepends=False)
        n = 0
        for i, l in enumerate(lines):
            # skip fenced code blocks crudely
            nl, c = fix_line(l)
            if c:
                lines[i] = nl
                n += c
                print('%s:%d | %s' % (f, i + 1, nl.strip()[:76]))
        if n:
            io.open(f, 'w', encoding='utf-8', newline='\n').write('\n'.join(lines) + '\n')
        total += n
    print('---- fixed pairs:', total)


main()
