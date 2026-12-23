#!/usr/bin/env python3
# 窓 [t0, t1] のコンテナ別 CPU [m] を生カウンタの差分で出す (rate() は窓の端で過小になるので使わない)。
# 各時刻で「その時刻以前の最後のサンプル」(値と時刻) を取り、(最後 − 最初) ÷ (時刻差) × 1000。Pod ごとに出して container で合計。
# 使い方: python3 cpuraw.py <state> <t0 unix> <t1 unix>  → CSV 行 (state,container,pods,cpu_m,dt_s) を標準出力へ
import sys, json, urllib.request, urllib.parse, collections
state, t0, t1 = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
SEL = '{namespace="sn-test",container!="",container!="POD"}'
def last(t):
    u = 'http://localhost:9091/api/v1/query?' + urllib.parse.urlencode({'query': f'container_cpu_usage_seconds_total{SEL}[90s]', 'time': t})
    out = {}
    for r in json.load(urllib.request.urlopen(u))['data']['result']:
        ts, v = r['values'][-1]
        out[(r['metric']['container'], r['metric']['pod'])] = (float(ts), float(v))
    return out
A, B = last(t0), last(t1)
agg = collections.defaultdict(lambda: [0, 0.0, []])
for k in A.keys() & B.keys():
    (ta, va), (tb, vb) = A[k], B[k]
    if tb <= ta: continue
    a = agg[k[0]]; a[0] += 1; a[1] += 1000 * (vb - va) / (tb - ta); a[2].append(tb - ta)
for c, (n, m, dts) in sorted(agg.items()):
    print(f'{state},{c},{n},{m:.1f},{min(dts):.0f}')
