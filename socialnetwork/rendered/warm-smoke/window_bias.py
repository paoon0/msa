#!/usr/bin/env python3
# warm-smoke: 「慣らし W 秒 + 計測 180 秒」の窓の平均が、点の終わりの定常 ([end-180, end-15]) から何 % ずれるか (W = 30/60/90/120)。
# 入力 warm-series.csv・steps.csv (analyze_warm.py の後に実行)。窓と定常の区間は一部重なるので、ずれはやや小さめに出る。
import csv, os
here = os.path.dirname(os.path.abspath(__file__))
rows = list(csv.DictReader(open(os.path.join(here, 'warm-series.csv'), encoding='utf-8-sig')))
steps = [s for s in csv.DictReader(open(os.path.join(here, 'steps.csv'), encoding='utf-8-sig')) if s['label'] != 'idle' and not s['label'].startswith('fill')]
keys = ['scalable_m', 'nginx-thrift_m', 'post-storage-service_m', 'user-timeline-service_m', 'compose-post-service_m']
print('keys:', keys)
for st in steps:
    s, e = int(st['start_unix']), int(st['end_unix'])
    rr = [r for r in rows if e - 180 <= int(r['t_unix']) <= e - 15]
    ref = {k: sum(float(r[k]) for r in rr) / len(rr) for k in keys}
    out = []
    for W in (30, 60, 90, 120):
        win = [r for r in rows if s + W < int(r['t_unix']) <= s + W + 180]
        out.append('W%d:' % W + ' '.join('%+.1f' % (100 * (sum(float(r[k]) for r in win) / len(win) / ref[k] - 1)) if ref[k] > 20 else '-' for k in keys))
    print(st['label'].ljust(12), ' | '.join(out))
