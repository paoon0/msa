#!/usr/bin/env python3
# c200-smoke の解析 (2026-12-08): 投稿 15 万件 (S15) と約 49 万件 (S49) で、同じ 4 点の CPU を比べる。
# 入力 cpu.csv (cpu_window.py の出力、窓 = k6 開始 +70〜+230 s)。出力 compare-states.csv (BOM)・標準出力。
import csv, os, collections
here = os.path.dirname(os.path.abspath(__file__))
SCAL = ['nginx-thrift', 'compose-post-service', 'post-storage-service', 'user-timeline-service', 'home-timeline-service',
        'social-graph-service', 'text-service', 'unique-id-service', 'url-shorten-service', 'user-mention-service',
        'user-service', 'media-service', 'media-frontend']
isdb = lambda c: any(s in c for s in ('mongodb', 'redis', 'memcached'))
cpu = collections.defaultdict(dict); bad = []
for r in csv.DictReader(open(os.path.join(here, 'cpu.csv'), encoding='utf-8-sig')):
    cpu[r['point']][r['container']] = float(r['cpu_m'])
    if r['invalid_pods'] != '0': bad.append((r['point'], r['container']))
rows = []
for p in ['U400', 'U400C100', 'C200', 'U800C200']:
    a, b = cpu['S15-' + p], cpu['S49-' + p]
    keys = SCAL + sorted(c for c in a if isdb(c)) + ['スケール対象の合計', 'DB の合計']
    a['スケール対象の合計'] = sum(a.get(c, 0) for c in SCAL); b['スケール対象の合計'] = sum(b.get(c, 0) for c in SCAL)
    a['DB の合計'] = sum(v for c, v in a.items() if isdb(c)); b['DB の合計'] = sum(v for c, v in b.items() if isdb(c))
    for c in keys:
        x, y = a.get(c, 0), b.get(c, 0)
        rows.append([p, c, round(x, 1), round(y, 1), round(y - x, 1), '%+.1f%%' % (100 * (y / x - 1)) if x >= 10 else ''])
with open(os.path.join(here, 'compare-states.csv'), 'w', newline='', encoding='utf-8-sig') as f:
    w = csv.writer(f); w.writerow(['point', 'container', 'S15_m', 'S49_m', 'diff_m', 'diff_pct']); w.writerows(rows)
for r in rows:
    if r[2] >= 30 or r[1].endswith('合計'): print(r)
print('invalid:', bad)
