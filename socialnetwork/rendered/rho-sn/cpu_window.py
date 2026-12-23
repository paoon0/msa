#!/usr/bin/env python3
# 計測窓 [a, b] のコンテナ別 CPU [m] (2026-12-08、アヌビス必須 4)。
# 窓の**内側**にある生サンプルだけを使う: Pod ごとに窓内の最初と最後のサンプルの差 ÷ その 2 つの実時刻差 × 1000、Pod を container で合計。
#   (state-smoke の cpuraw.py は「窓の端より前の最後のサンプル」を使うので最大 15 s 窓の外に食い込んでいた。)
#   値が途中で減った (カウンタのリセット = 再起動) Pod は invalid=1 を付けて合計から外し、数を残す。
# 生サンプルはそのまま raw CSV にも追記する (point,container,pod,ts,cpu_seconds)。
# 使い方: python3 cpu_window.py <point> <a unix> <b unix> <out.csv> <raw.csv>   (Prometheus は localhost:9091)
import sys, json, urllib.request, urllib.parse, collections, os
pt, a, b, out, raw = sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), sys.argv[4], sys.argv[5]
SEL = '{namespace="sn-test",container!="",container!="POD"}'
q = 'container_cpu_usage_seconds_total%s[%ds]' % (SEL, int(b - a) + 20)
u = 'http://localhost:9091/api/v1/query?' + urllib.parse.urlencode({'query': q, 'time': b})
res = json.load(urllib.request.urlopen(u, timeout=30))['data']['result']
def opn(p, hdr):
    new = not os.path.exists(p); f = open(p, 'a', encoding='utf-8-sig' if new else 'utf-8', newline='')
    if new: f.write(hdr + '\n')
    return f
agg = collections.defaultdict(lambda: [0, 0.0, [], 0])   # pods, m, dts, invalid
with opn(raw, 'point,container,pod,ts,cpu_seconds') as fr:
    for r in res:
        c, p = r['metric']['container'], r['metric']['pod']
        xs = [(float(t), float(v)) for t, v in r['values']]
        for t, v in xs: fr.write(f'{pt},{c},{p},{t},{v}\n')
        xs = [x for x in xs if a <= x[0] <= b]
        if len(xs) < 2: agg[c][3] += 1; continue
        if any(y[1] < x[1] for x, y in zip(xs, xs[1:])): agg[c][3] += 1; continue
        (ta, va), (tb, vb) = xs[0], xs[-1]
        g = agg[c]; g[0] += 1; g[1] += 1000 * (vb - va) / (tb - ta); g[2].append(tb - ta)
with opn(out, 'point,container,pods,cpu_m,dt_min_s,dt_max_s,invalid_pods') as fo:
    for c, (n, m, dts, bad) in sorted(agg.items()):
        fo.write(f'{pt},{c},{n},{m:.1f},{min(dts) if dts else 0:.0f},{max(dts) if dts else 0:.0f},{bad}\n')
