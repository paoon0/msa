#!/usr/bin/env python3
"""run_rho.sh から呼ばれ、1 点ぶんの記録を書く (2026-12-08、OB の _write_mixpoint.py を SN 用に写した。直接は使わない)。

引数: PREFIX cycle replicas order seed point rate_u rate_c k6log posts_before posts_after warm meas
  PREFIX = 出力の頭 (例 .../rho-sn1/results)。Prometheus へは Pod promq (namespace sn-tools、run_rho.sh が用意) の中から curl で問い合わせる (OB の measure-mix-cpu.sh と同じ方式)。
計測窓 = k6 の開始 + WARM + 10 s 〜 k6 の開始 + WARM + MEAS − 10 s (OB の measure-mix-cpu.sh と同じく計測 180 s の両端 10 s 内側 = 160 s)。
出力 (すべて BOM 付き。無ければ見出しを書く):
  PREFIX.csv        1 行 = 1 点 × 1 コンテナ (同じ Deployment の Pod は合計)。k6 の結果・投稿数・CPU・枠・絞り・ノード・周波数・温度・status
  PREFIX-raw.csv    1 行 = 1 点 × 1 Pod × 1 記録 (CPU 時間の累計そのもの、窓の中だけ)
  PREFIX-series.csv 1 行 = 1 点 × 1 Pod × 隣り合う 2 記録の間の平均 CPU
  PREFIX-times.csv  1 行 = 1 点。k6 の開始・窓・要約の時刻、Prometheus に問い合わせた区間、status
CPU は rate() を使わず、窓の中の生の記録の (最後 − 最初) ÷ その時刻差 (rate() は端の間隔ぶん過小になるため。2026-11-20 の決定)。
台数の照合 (アヌビス必須 3): スケール対象 13 サービスは期待台数 = replicas、それ以外 (DB・jaeger) は 1。
  窓の中で差が取れた Pod の数 (pods) が期待と違う、または巻き戻り・記録不足の Pod がある (invalid_pods > 0) と、その行の status に理由を書く。
点を黙って落とさない (アヌビス必須 4): k6 の要約や Prometheus が取れないときも、times と results に status 付きで行を残す。
"""
import sys, os, re, json, csv, collections, subprocess

(prefix, cyc, reps, order, seed, pt, ru, rc, k6log, pb, pa, warm, meas) = sys.argv[1:14]
reps, ru, rc, warm, meas = int(reps), int(ru), int(rc), int(warm), int(meas)
NS = 'sn-test'
SCAL = ['nginx-thrift', 'compose-post-service', 'post-storage-service', 'user-timeline-service', 'home-timeline-service',
        'social-graph-service', 'text-service', 'unique-id-service', 'url-shorten-service', 'user-mention-service',
        'user-service', 'media-service', 'media-frontend']
PROM = 'http://prometheus-grafana-kube-pr-prometheus.monitoring.svc:9090/api/v1/query'


def opn(path, hdr):
    new = not os.path.exists(path) or os.path.getsize(path) == 0
    f = open(path, 'a', encoding='utf-8-sig' if new else 'utf-8', newline='')
    w = csv.writer(f)
    if new:
        w.writerow(hdr)
    return f, w


def q(expr, t):
    for _ in range(5):
        try:
            out = subprocess.run(['kubectl', 'exec', 'promq', '-n', 'sn-tools', '--', 'curl', '-s', '--max-time', '40', PROM,
                                  '--data-urlencode', 'query=' + expr, '--data-urlencode', f'time={t}'],
                                 capture_output=True, text=True, timeout=60).stdout
            r = json.loads(out)
            if r.get('status') == 'success':
                return r['data']['result']
        except Exception:
            pass
    return None


def dep_of(pod):
    m = re.match(r'^(.*)-[a-z0-9]{8,10}-[a-z0-9]{5}$', pod)
    if m:
        return m.group(1)
    m = re.match(r'^(.*)-[a-z0-9]{5}$', pod)   # Job の Pod (k6rho-xxxxx)
    return m.group(1) if m else pod


status = []
# ---- k6 の要約と開始時刻 ----
txt = open(k6log, encoding='utf-8', errors='replace').read() if os.path.exists(k6log) else ''
m = re.search(r'@@@K6_START@@@ (\d+)', txt)
k6s = int(m.group(1)) if m else None
m = re.search(r'@@@K6_SUMMARY@@@ (\{.*\})', txt)
summ = json.loads(m.group(1)) if m else None
if summ is None:
    status.append('k6_summary_missing')
if k6s is None:
    status.append('k6_start_missing')
K = {}
for s, p in (('uread', 'u'), ('compose', 'c')):
    x = (summ or {}).get(s) or {}
    for k in ('achieved', 'started_win', 'dropped_win', 'reqs_win', 'failed_win', 'failed_rate_win', 'p50_ms', 'p95_ms', 'p99_ms', 'max_ms',
              'reqs', 'failed_rate', 'dropped'):
        K[f'{p}_{k}'] = x.get(k, '')
    tgt = ru if p == 'u' else rc
    if summ is not None and tgt > 0 and s not in summ:
        status.append(f'{p}_summary_missing')

# ---- Prometheus (窓が決まるときだけ) ----
cpu_rows, raw_rows, ser_rows = [], [], []
a = b = None
node = {'node_cores': '', 'freq_ghz': '', 'temp_max_c': ''}
if k6s is not None:
    a = k6s / 1000 + warm + 10
    b = k6s / 1000 + warm + meas - 10
    w = int(round(b - a))
    SEL = f'namespace="{NS}",container!="",container!="POD"'
    raw = q(f'container_cpu_usage_seconds_total{{{SEL}}}[{w}s]', b)
    req = q(f'sum by(pod,container)(kube_pod_container_resource_requests{{namespace="{NS}",resource="cpu"}})', b)
    lim = q(f'sum by(pod,container)(kube_pod_container_resource_limits{{namespace="{NS}",resource="cpu"}})', b)
    thp = q(f'sum by(pod,container)(increase(container_cpu_cfs_throttled_periods_total{{{SEL}}}[{w}s]))', b)
    allp = q(f'sum by(pod,container)(increase(container_cpu_cfs_periods_total{{{SEL}}}[{w}s]))', b)
    ths = q(f'sum by(pod,container)(rate(container_cpu_cfs_throttled_seconds_total{{{SEL}}}[{w}s]))', b)
    nod = q(f'sum(rate(node_cpu_seconds_total{{mode!="idle"}}[{w}s]))', b)
    frq = q(f'avg(avg_over_time(node_cpu_scaling_frequency_hertz[{w}s]))', b)
    tmp = q(f'max(max_over_time(node_hwmon_temp_celsius[{w}s]))', b)
    if raw is None:
        status.append('prom_cpu_failed')
        raw = []
    one = lambda r, f: round(f(float(r[0]['value'][1])), 3) if r else ''
    node = {'node_cores': one(nod, lambda x: x), 'freq_ghz': one(frq, lambda x: x / 1e9), 'temp_max_c': one(tmp, lambda x: x)}
    by_pc = lambda res: {(r['metric'].get('pod'), r['metric'].get('container')): float(r['value'][1]) for r in (res or [])}
    REQ, LIM, THP, ALLP, THS = map(by_pc, (req, lim, thp, allp, ths))
    # (deploy, container) ごとに Pod を合計
    agg = collections.defaultdict(lambda: {'pods': 0, 'invalid': 0, 'mc': 0.0, 'req': 0.0, 'lim': 0.0, 'thp': 0.0, 'allp': 0.0, 'ths': 0.0, 'thr': [], 'podnames': []})
    for r in raw:
        pod, cont = r['metric'].get('pod', '?'), r['metric'].get('container', '?')
        dp = dep_of(pod)
        xs = sorted((float(t), float(v)) for t, v in r['values'])
        for t, v in xs:
            raw_rows.append([cyc, reps, order, pt, dp, cont, pod, round(t, 3), round(t - a, 3), v])
        g = agg[(dp, cont)]
        g['podnames'].append(pod)
        bad = len(xs) < 2 or any(y[1] < x[1] for x, y in zip(xs, xs[1:]))
        for (t0, v0), (t1, v1) in zip(xs, xs[1:]):
            if v1 >= v0 and t1 > t0:
                ser_rows.append([cyc, reps, order, pt, dp, cont, pod, round(t0 - a, 3), round(t1 - a, 3), round(t1 - t0, 3),
                                 round((v1 - v0) / (t1 - t0) * 1000, 1)])
        if bad:
            g['invalid'] += 1
            continue
        (t0, v0), (t1, v1) = xs[0], xs[-1]
        g['pods'] += 1
        g['mc'] += 1000 * (v1 - v0) / (t1 - t0)
        g['req'] += 1000 * REQ.get((pod, cont), 0)
        g['lim'] += 1000 * LIM.get((pod, cont), 0)
        g['thp'] += THP.get((pod, cont), 0)
        g['allp'] += ALLP.get((pod, cont), 0)
        # 絞りの割合は Pod ごとに出して最大を取る (OB の _write_mixpoint.py と同じ。2026-12-16 ユーザ「OBに合わせて」。それまでは Pod を合計してから割合、小数 2 桁)
        if ALLP.get((pod, cont), 0) > 0:
            g['thr'].append(100 * THP.get((pod, cont), 0) / ALLP[(pod, cont)])
        g['ths'] += 1000 * THS.get((pod, cont), 0)
    # 期待される Deployment が丸ごと無い場合も行を作る (系列が無い Pod は invalid にも数えられないため)
    for d in SCAL:
        if not any(k[0] == d for k in agg):
            agg[(d, d)]   # 触るだけで pods=0 の行ができる (defaultdict)
    for (dp, cont), g in sorted(agg.items()):
        if dp == 'k6rho':
            exp = ''
        else:
            exp = reps if dp in SCAL else 1
        st = []
        if exp != '' and g['pods'] != exp:
            st.append(f'pods={g["pods"]}/expected={exp}')
        if g['invalid']:
            st.append(f'invalid_pods={g["invalid"]}')
        cpu_rows.append([dp, cont, g['pods'], exp, g['invalid'], round(g['mc'], 1), round(g['req']), round(g['lim']),
                         round(max(g['thr']), 1) if g['thr'] else 0, round(g['ths'], 1), ';'.join(st) or 'ok'])
    bad_rows = [r for r in cpu_rows if r[-1] != 'ok' and r[0] != 'k6rho']
    if bad_rows:
        status.append('pods_mismatch:' + '|'.join(f'{r[0]}/{r[1]}({r[-1]})' for r in bad_rows))

if os.environ.get('RESTARTED', '').strip():
    status.append('restarted:' + '|'.join(os.environ['RESTARTED'].split()))
pst = ';'.join(status) or 'ok'
# ---- 書き出し ----
HEAD = ['cycle', 'replicas', 'order', 'seed', 'point', 'u_target', 'c_target',
        'u_achieved', 'c_achieved', 'u_dropped_win', 'c_dropped_win', 'u_failed_rate_win', 'c_failed_rate_win',
        'u_p50', 'u_p95', 'u_p99', 'c_p50', 'c_p95', 'c_p99',
        'u_reqs_all', 'c_reqs_all', 'u_dropped_all', 'c_dropped_all', 'posts_before', 'posts_after',
        'deploy', 'container', 'pods', 'pods_expected', 'invalid_pods', 'usage_mc', 'req_mc', 'lim_mc', 'throttle_pct', 'throttled_mc',
        'node_cores', 'freq_ghz', 'temp_max_c', 'row_status', 'point_status']
pre = [cyc, reps, order, seed, pt, ru, rc,
       K['u_achieved'], K['c_achieved'], K['u_dropped_win'], K['c_dropped_win'], K['u_failed_rate_win'], K['c_failed_rate_win'],
       K['u_p50_ms'], K['u_p95_ms'], K['u_p99_ms'], K['c_p50_ms'], K['c_p95_ms'], K['c_p99_ms'],
       K['u_reqs'], K['c_reqs'], K['u_dropped'], K['c_dropped'], pb, pa]
post = [node['node_cores'], node['freq_ghz'], node['temp_max_c']]
f, wr = opn(prefix + '.csv', HEAD)
with f:
    if cpu_rows:
        for r in cpu_rows:
            wr.writerow(pre + r[:-1] + post + [r[-1], pst])
    else:
        wr.writerow(pre + [''] * 10 + post + ['', pst])
f, wr = opn(prefix + '-raw.csv', ['cycle', 'replicas', 'order', 'point', 'deploy', 'container', 'pod', 't_unix', 't_off', 'cpu_seconds_total'])
with f:
    wr.writerows(raw_rows)
f, wr = opn(prefix + '-series.csv', ['cycle', 'replicas', 'order', 'point', 'deploy', 'container', 'pod', 't_from_off', 't_to_off', 'dt_s', 'usage_mc'])
with f:
    wr.writerows(ser_rows)
f, wr = opn(prefix + '-times.csv', ['cycle', 'replicas', 'order', 'point', 'k6_start', 'k6_meas_from', 'k6_meas_to', 'k6_summary_at',
                                    'prom_from', 'prom_to', 'margin_start_s', 'margin_end_s', 'point_status'])
with f:
    if k6s is not None:
        mf, mt = k6s / 1000 + warm, k6s / 1000 + warm + meas
        sa = (summ or {}).get('k6_summary_ms')
        wr.writerow([cyc, reps, order, pt, round(k6s / 1000, 3), round(mf, 3), round(mt, 3), round(sa / 1000, 3) if sa else '',
                     round(a, 3), round(b, 3), round(a - mf, 3), round(mt - b, 3), pst])
    else:
        wr.writerow([cyc, reps, order, pt] + [''] * 8 + [pst])

# ---- 画面 (ログ) ----
fmt = lambda x: '-' if x in ('', None) else (f'{x:.1f}' if isinstance(x, float) else str(x))
print(f'  -> U {fmt(K["u_achieved"])}/{ru} C {fmt(K["c_achieved"])}/{rc} 回/s  取りこぼし(窓) U={fmt(K["u_dropped_win"])} C={fmt(K["c_dropped_win"])}'
      f'  p50 U={fmt(K["u_p50_ms"])} C={fmt(K["c_p50_ms"])} ms  投稿 {pb}→{pa}  ノード={node["node_cores"]} コア  周波数={node["freq_ghz"]} GHz'
      f'  最高温度={node["temp_max_c"]}℃  status={pst}')
for r in cpu_rows:
    if r[0] in SCAL:
        print('     %-24s Pod %s/%s  %7.1f m  絞り %5.2f%%  %s' % (r[0], r[2], r[3], r[5], r[8], '' if r[-1] == 'ok' else '!! ' + r[-1]))
hot = [r for r in cpu_rows if r[8] > 5]
if hot:
    print('     !! 絞り 5% 超 (解析で捨てる): ' + ', '.join('%s=%.0f%%' % (r[0], r[8]) for r in hot))
