#!/usr/bin/env python3
"""stress2 (周波数固定の耐久スモーク) の頭打ちの判定 (2026-12-20、結果を見る前に PLAN-ss-stress2.md §4 の規則どおりに書いた)。
使い方: python3 analyze_stress2.py [results-stress2.csv]
読むもの: results-stress2.csv (1 行 = 1 点 × 1 コンテナ)、results-stress2-series.csv (記録の間隔ごとの CPU)
書くもの: analysis-stress2.csv (BOM 付き UTF-8、1 行 = サイクル × ラダー × 段) と標準出力の表
規則 (各ラダー・各サイクル):
  1. 下の 4 段で引いた直線 (総周/s = b + v に対する front-end の CPU) の予測より、実測が 3% 以上低い
  2. 計測窓の平均が 950 m 以上で、記録の間隔ごとの値の揺れ (最大 − 最小) が 50 m 以下
  どちらかに最初に当たった段 = 頭打ちの段。格子の上限 = その 1 つ下の段。補助として p99・取りこぼしも並べる (判定には使わない)。
  ラダーの中では閲覧÷購入の比が一定なので、横軸は総周/s (b + v) にする (購入だけ・閲覧だけはそれぞれ b・v そのもの)。
"""
import csv, os, sys, collections

D = os.path.dirname(os.path.abspath(__file__))
P = sys.argv[1] if len(sys.argv) > 1 else os.path.join(D, 'results-stress2.csv')
S = P[:-4] + '-series.csv'
LADDERS = {'mix1 (v/b=1)': 1.0, 'mix2 (v/b=2.5)': 2.5, 'mix3 (v/b=5)': 5.0, 'buy': 0.0, 'view': None}


def ladder(b, v):
    if v == 0:
        return 'buy'
    if b == 0:
        return 'view'
    r = v / b
    return min((k for k, x in LADDERS.items() if x), key=lambda k: abs(LADDERS[k] - r))


fe = {}
for r in csv.DictReader(open(P, encoding='utf-8-sig')):
    if r['deploy'] != 'front-end' or r['container'] != 'front-end':
        continue
    b, v = float(r['buy_target']), float(r['view_target'])
    fe[(r['cycle'], r['point'])] = dict(b=b, v=v, mc=float(r['usage_mc']), p99b=r['buy_p99'], p99v=r['view_p99'],
                                         db=r['buy_dropped_win'], dv=r['view_dropped_win'], temp=r['temp_max_c'], ghz=r['freq_ghz'])
# CPU は -raw.csv の生カウンタ差分で置き換える (2026-12-23、analyze_rho_ss.py と同じ。OB・SN に揃える)
RAWP = P[:-4] + '-raw.csv'
if os.path.exists(RAWP):
    g = collections.defaultdict(list)
    for r in csv.DictReader(open(RAWP, encoding='utf-8-sig')):
        if r['deploy'] == 'front-end' and r['container'] == 'front-end':
            g[(r['cycle'], r['point'], r['pod'])].append((float(r['t_unix']), float(r['cpu_seconds_total'])))
    raw = collections.defaultdict(float)
    for k, v in g.items():
        if len(v) >= 2:
            v.sort(); raw[k[:2]] += 1000 * (v[-1][1] - v[0][1]) / (v[-1][0] - v[0][0])
    for k in fe:
        if k in raw:
            fe[k]['mc'] = raw[k]
sw = collections.defaultdict(list)
if os.path.exists(S):
    for r in csv.DictReader(open(S, encoding='utf-8-sig')):
        if r['deploy'] == 'front-end' and r['container'] == 'front-end':
            sw[(r['cycle'], r['point'])].append(float(r['usage_mc']))

groups = collections.defaultdict(list)
for (c, p), x in fe.items():
    groups[(c, ladder(x['b'], x['v']))].append((x['b'] + x['v'], p, x))

rows = []
for (c, lad), L in sorted(groups.items()):
    L.sort()
    xs = [t for t, _, _ in L[:4]]
    ys = [x['mc'] for _, _, x in L[:4]]
    fit = None
    if len(xs) >= 2:
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        sxx = sum((a - mx) ** 2 for a in xs)
        k = sum((a - mx) * (y - my) for a, y in zip(xs, ys)) / sxx if sxx else 0
        fit = (my - k * mx, k)
    hit = None
    for i, (t, p, x) in enumerate(L):
        pred = fit[0] + fit[1] * t if fit else None
        dev = (x['mc'] / pred - 1) if pred else None
        s = sw.get((c, p), [])
        rng = (max(s) - min(s)) if s else None
        r1 = dev is not None and i >= 4 and dev <= -0.03
        r2 = x['mc'] >= 950 and rng is not None and rng <= 50
        flag = 'rule1' if r1 else ('rule2' if r2 else '')
        if flag and hit is None:
            hit = i
        rows.append([c, lad, p, int(x['b']), int(x['v']), round(x['mc'], 1), '' if pred is None else round(pred, 1),
                     '' if dev is None else round(100 * dev, 2), '' if rng is None else round(rng, 1), len(s), flag,
                     x['p99b'], x['p99v'], x['db'], x['dv'], x['temp'], x['ghz']])
    top = L[hit - 1][1] if hit else (L[-1][1] + ' (頭打ちなし、最後の段)' if hit is None else '(最初の段で頭打ち)')
    rows.append([c, lad, '上限 (頭打ちの 1 つ下)', '', '', '', '', '', '', '', top] + [''] * 6)

H = ['cycle', 'ladder', 'point', 'buy', 'view', 'fe_mc', 'fe_pred_from_low4', 'dev_pct', 'fe_range_mc', 'n_intervals', 'saturation',
     'buy_p99', 'view_p99', 'buy_dropped_win', 'view_dropped_win', 'temp_max_c', 'freq_ghz']
with open(os.path.join(D, 'analysis-stress2.csv'), 'w', encoding='utf-8-sig', newline='') as f:
    w = csv.writer(f); w.writerow(H); w.writerows(rows)
print('| ' + ' | '.join(H) + ' |'); print('|' + '---|' * len(H))
for r in rows:
    print('| ' + ' | '.join(str(x) for x in r) + ' |')
