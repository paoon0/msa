#!/usr/bin/env python3
"""rho-sn1 の ρ を生データから辿り直す検算 (2026-12-15 作成)。

段 1: results-raw.csv (Pod ごとの CPU 時間の累計) → 点 × Deployment × コンテナの CPU [m] を計算し直し、results.csv の usage_mc と比べる。
      計算 = Pod ごとに (窓内の最後の記録 − 最初の記録) ÷ その時刻差 × 1000 を、同じ点・Deployment・コンテナで足す (write_point.py と同じ)。
段 2: Prometheus に残っている元の記録 (保存 180 日) と results-raw.csv を、点ごとに 1 Pod ずつ突き合わせる (--prom を付けたときだけ)。
段 3 (別コマンド): analyze_rho_sn.py を results.csv に流し直して analysis-rho-sn.csv と比べる、make_rho_table.py で rho-table.csv と比べる。

使い方: python3 -I verify_rho_chain.py [--prom]
"""
import csv, collections, json, subprocess, sys

D = '/home/mizuki/ダウンロード/DeathStarBench/rendered/rho-sn1'
PROM = 'http://prometheus-grafana-kube-pr-prometheus.monitoring.svc:9090/api/v1/query'

raw = collections.defaultdict(list)
for r in csv.DictReader(open(D + '/results-raw.csv', encoding='utf-8-sig')):
    raw[(r['cycle'], r['replicas'], r['order'], r['deploy'], r['container'], r['pod'])].append((float(r['t_unix']), float(r['cpu_seconds_total'])))

tot = collections.defaultdict(float)
for (c, rep, o, dep, ct, pod), v in raw.items():
    v.sort()
    tot[(c, rep, o, dep, ct)] += (v[-1][1] - v[0][1]) / (v[-1][0] - v[0][0]) * 1000

n = miss = 0; worst = (0, None)
for r in csv.DictReader(open(D + '/results.csv', encoding='utf-8-sig')):
    k = (r['cycle'], r['replicas'], r['order'], r['deploy'], r['container'])
    if r['usage_mc'] == '':
        continue
    if k not in tot:
        miss += 1; continue
    d = abs(float(r['usage_mc']) - tot[k]); n += 1
    if d > worst[0]:
        worst = (d, k)
print('段 1: results.csv の行 %d 件を照合、生データに無い行 %d 件、最大差 %.3f m %s' % (n, miss, worst[0], worst[1] or ''))
print('      判定:', 'OK (丸めの範囲 0.1 m 以内)' if worst[0] <= 0.1 and miss == 0 else 'NG')

if '--prom' in sys.argv:
    # Prometheus の ClusterIP を引いて直接問い合わせる (サービス名はクラスタ外から引けないため)
    ip = subprocess.run(['kubectl', 'get', 'svc', '-n', 'monitoring', 'prometheus-grafana-kube-pr-prometheus',
                         '-o', 'jsonpath={.spec.clusterIP}'], capture_output=True, text=True).stdout.strip()
    url = PROM.replace('prometheus-grafana-kube-pr-prometheus.monitoring.svc', ip)
    first = {}
    for (c, rep, o, dep, ct, pod), v in sorted(raw.items()):
        first.setdefault((c, rep, o), (dep, ct, pod, sorted(v)))
    ok = ng = 0
    for (c, rep, o), (dep, ct, pod, v) in sorted(first.items()):
        t0, t1 = v[0][0], v[-1][0]
        q = 'container_cpu_usage_seconds_total{namespace="sn-test",pod="%s",container="%s"}[%ds]' % (pod, ct, int(t1 - t0) + 2)
        out = subprocess.run(['curl', '-s', '--max-time', '10', url, '--data-urlencode', 'query=' + q,
                              '--data-urlencode', 'time=%.3f' % (t1 + 0.001)], capture_output=True, text=True).stdout
        try:
            vals = {round(float(t), 3): float(x) for t, x in json.loads(out)['data']['result'][0]['values']}
        except Exception:
            ng += 1; print('  取れない:', c, rep, o, pod); continue
        if all(round(t, 3) in vals and abs(vals[round(t, 3)] - x) < 1e-6 for t, x in v):
            ok += 1
        else:
            ng += 1; print('  不一致:', c, rep, o, pod)
    print('段 2: 点ごとに 1 Pod (%d 点) を Prometheus と突き合わせ: 一致 %d、不一致・取得不可 %d' % (ok + ng, ok, ng))
