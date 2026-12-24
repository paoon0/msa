#!/usr/bin/env python3
"""run_coloc2.sh から 1 点ごとに呼ばれ、記録を書く (2026-12-16。coloc-sn1/coloc_point.py を広げた。直接は使わない)。

引数: OUT arms.json phase cycle arm order mix seed start_replicas u c k6log posts_before posts_after warm meas
環境変数 (駆動から): RESTARTED, FRAMES_OK, COOL_WAIT, TEMP_START, K6_IMAGE_ID, K6_IMAGE_WANT, LOCALHOST (host:guest:port:本数 ... の並び)
書くもの (OUT の中、BOM 付き。無ければ見出しを書く):
  results.csv       1 行 = 1 点
  replicas-all.csv  1 行 = 1 点 × 処理サービスの Deployment (窓の時間平均・最頻・最小・最大・窓の始めの台数・窓の中で変わったか)
  cpu-all.csv       1 行 = 1 点 × Deployment × コンテナ (Pod 数、途中だけいた Pod 数、Pod 間の偏り = 最大 ÷ 平均、絞りの割合の Pod の最大)
  cpu-raw.csv       Pod ごとの CPU 累計の生の記録
  results-times.csv 時刻の表 (k6 の開始・k6 の窓・集計の区間)
計測の区間 = k6 の開始 + WARM + 10 s 〜 k6 の開始 + WARM + MEAS − 10 s (両端 10 s を削る。OB bundle-vs-loss2.sh・coloc-sn1 と同じ)。
台数 = hpa-timeline.csv (15 秒ごと) の、この点のラベルで区間に入る記録の hpa_current (HPA が無ければ spec) の単純平均 (OB の時間平均の台数と同じ)。
  最頻値が同数なら空欄 + point_status に mode_tie。吸収されたサービスの台数の列には、同居 Pod の Deployment の台数を入れる (列 <s>_where に置き場所)。
CPU (コンテナ) = 区間の生カウンタを cpu-raw.csv に保存するだけ。サービスごとの合計はここでは出さない (2026-12-18 ユーザ指示で削除。
  Pod ごとの「差 ÷ 時刻差」を足す式は、窓の途中だけいた Pod を窓全体にいたように数えて過大になる。合計は解析側で Pod の在窓時間で重み付けして出す)。
  cpu-all.csv の pod_max_over_mean は Pod ごとの「差 ÷ 時刻差」(その Pod がいた間の平均) の最大 ÷ 平均、throttle_pct_max は絞りの割合の Pod の最大。
node_cpu_sec / softirq_cpu_sec / k6_cpu_sec = 区間の increase() (OB bundle-vs-loss2.sh と同じ式。CPU 秒なので区間の長さで割ればコア)。
予約枠: reserved_core_sec = 区間の ns_running_cores の平均 × 区間長、pending_core_sec も同様、reserved_avg_cores = その平均 (OB window_reserved.py と同じ考え方)。
  running_cores / pending_cores / pods / pending = 区間の最後の記録の値 (OB は窓の終わりの瞬間値)。
start_ok = k6 開始の 30 s 前〜開始後 15 s の記録で、吸収されていない全処理サービスの台数が START と一致 (記録が無い Deployment があれば 0。OB start_ok.py と同じ判定)。
点を黙って落とさない: k6 の要約や Prometheus が取れなくても行を残し、point_status に理由を書く。
"""
import sys, os, re, json, csv, collections, subprocess, datetime

(OUT, ARMS, phase, cyc, arm, order, mix, seed, start_rep, ru, rc, k6log, pb, pa, warm, meas) = sys.argv[1:17]
ru, rc, warm, meas, start_rep = int(ru), int(rc), int(warm), int(meas), int(start_rep)
NS = 'sn-test'
PROM = 'http://prometheus-grafana-kube-pr-prometheus.monitoring.svc:9090/api/v1/query'
A = json.load(open(ARMS, encoding='utf-8'))
AD = A['arms'][arm]
LOGIC = A['logic']
PAIR = {'nginx': 'nginx-thrift', 'compose': 'compose-post-service', 'utl': 'user-timeline-service', 'pstore': 'post-storage-service',
        'text': 'text-service', 'uniqid': 'unique-id-service'}   # text・uniqid は 2026-12-17 に pD・pE のため追加
host_of = {x['guest']: x['host'] for x in AD['localhost']}
E = os.environ.get


def opn(path, hdr):
    new = not os.path.exists(path) or os.path.getsize(path) == 0
    f = open(path, 'a', encoding='utf-8-sig' if new else 'utf-8', newline='')
    w = csv.writer(f, lineterminator='\n')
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
    m = re.match(r'^(.*)-[a-z0-9]{5}$', pod)
    return m.group(1) if m else pod


def mode_of(xs):
    c = collections.Counter(xs)
    top = max(c.values())
    ms = [k for k, v in c.items() if v == top]
    return ms[0] if len(ms) == 1 else None


status = []
# ---- k6 ----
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
KEYS = [('achieved', 'achieved'), ('dropped_win', 'dropped_win'), ('dropped', 'dropped_all'), ('reqs', 'reqs_all'), ('started_win', 'started_win'),
        ('failed_rate_win', 'failed_rate_win'), ('failed_rate', 'failed_rate_all'), ('p50_ms', 'p50'), ('p95_ms', 'p95'), ('p99_ms', 'p99'), ('max_ms', 'max')]
for s, p in (('uread', 'u'), ('compose', 'c')):
    x = (summ or {}).get(s) or {}
    for k, col in KEYS:
        v = x.get(k, '')
        K[f'{p}_{col}'] = '' if v is None else v
    if summ is not None and (ru if p == 'u' else rc) > 0 and s not in summ:
        status.append(f'{p}_summary_missing')
for p, tgt in (('u', ru), ('c', rc)):
    v = K[f'{p}_dropped_win']
    if v != '' and tgt > 0 and v > 0.01 * tgt * meas:
        status.append(f'{p}_dropped_over_1pct')
    v = K[f'{p}_failed_rate_win']
    if v != '' and v > 0.01:
        status.append(f'{p}_failed_over_1pct')

a = b = None
if k6s is not None:
    a, b = k6s / 1000 + warm + 10, k6s / 1000 + warm + meas - 10
win = (b - a) if a is not None else None

# ---- 時系列 (hpa-timeline.csv) ----
TL = os.path.join(OUT, 'hpa-timeline.csv')
rep = collections.defaultdict(list)        # deploy -> [(t, 台数)]
early = collections.defaultdict(list)      # k6 開始から 15 s 以内
ns_t = {}                                  # t -> (run, pend, pend_ns)
pend_in_win = 0
if a is not None and os.path.exists(TL):
    with open(TL, encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            if (r['cycle'], r['arm'], r['order'], r['mix']) != (cyc, arm, order, mix):
                continue
            t = float(r['t_unix'])
            cur = r['hpa_current'] if r['hpa_current'] != '' else r['spec_replicas']
            # 2026-12-16 アヌビス 2-3: 記録係は k6 と無関係な位相で回るので、k6 開始の 30 s 前から数える (台数戻しの確認は点の始めに済んでいる)
            if k6s / 1000 - 30 <= t <= k6s / 1000 + 15 and r['deploy'] in LOGIC and cur not in ('', None):
                early[r['deploy']].append(int(float(cur)))
            if not (a <= t <= b):
                continue
            ns_t[t] = (float(r['ns_running_cores'] or 0), float(r['ns_pending_cores'] or 0), int(r['pending_ns_total'] or 0))
            if r['pending_ns_total'] not in ('', '0'):
                pend_in_win = 1
            if r['deploy'] in LOGIC and cur not in ('', None):
                if not rep[r['deploy']] or rep[r['deploy']][-1][0] != t:      # 同じ記録のコンテナ違いの行は 1 回だけ数える
                    rep[r['deploy']].append((t, int(float(cur))))
elif a is not None:
    status.append('timeline_missing')
nsamp = len(ns_t)
if a is not None and nsamp < 8:
    status.append(f'timeline_samples={nsamp}')

ties = []
rep_rows, stats = [], {}
for d in LOGIC:
    if d in AD['absorbed']:
        continue
    xs = [v for _, v in sorted(rep[d])]
    if not xs:
        status.append(f'replicas_missing:{d}')
        stats[d] = ['', '', '', '', '', '']
        continue
    mo = mode_of(xs)
    if mo is None:
        ties.append(d)
    stats[d] = [round(sum(xs) / len(xs), 3), '' if mo is None else mo, min(xs), max(xs), xs[0], 1 if min(xs) != max(xs) else 0]
    rep_rows.append([d, len(xs)] + stats[d])
if ties:
    status.append('mode_tie:' + ','.join(ties))
start_ok = 1
for d in LOGIC:
    if d in AD['absorbed']:
        continue
    if not early[d] or any(v != start_rep for v in early[d]):
        start_ok = 0
if not start_ok:
    status.append('start_not_ok')
pair_cols = []
for short, d in PAIR.items():
    where = host_of.get(d, d)
    pair_cols += (stats.get(where) or [''] * 6)[:4] + [where]
repl_str = ' '.join(f'{d}:{stats[d][0]}' for d in LOGIC if d in stats)
changed = ' '.join(d for d in LOGIC if d in stats and stats[d][5] == 1)
at_start = ' '.join(f'{d}:{stats[d][4]}' for d in LOGIC if d in stats)
if ns_t:
    ts = sorted(ns_t)
    res_avg = sum(ns_t[t][0] for t in ts) / len(ts)
    pend_avg = sum(ns_t[t][1] for t in ts) / len(ts)
    run_end, pend_end = ns_t[ts[-1]][0], ns_t[ts[-1]][1]
    res_sec, pend_sec = round(res_avg * win, 1), round(pend_avg * win, 1)
    res_avg = round(res_avg, 3)
else:
    res_avg = pend_avg = run_end = pend_end = res_sec = pend_sec = ''

# ---- FailedScheduling (k6 開始以後。点の終わりのイベント + 駆動が窓の始めに取ったイベントを uid で重ねる) ----
failsched = ''
if k6s is not None:
    uids = set()
    try:
        files = [subprocess.run(['kubectl', 'get', 'events', '-n', NS, '--field-selector', 'reason=FailedScheduling', '-o', 'json'],
                                capture_output=True, text=True, timeout=60).stdout]
        ef = E('EARLY_FS', '')
        if ef and os.path.exists(ef):
            files.append(open(ef, encoding='utf-8').read())
        for out in files:
            for e in json.loads(out or '{}').get('items', []):
                ts_ = e.get('lastTimestamp') or e.get('eventTime') or e.get('metadata', {}).get('creationTimestamp')
                if ts_ and datetime.datetime.fromisoformat(ts_.replace('Z', '+00:00')).timestamp() >= k6s / 1000:
                    uids.add(e['metadata']['uid'])
        failsched = len(uids)
        if failsched:
            pend_in_win = 1
    except Exception:
        status.append('events_failed')

# ---- Prometheus ----
cpu_rows, raw_rows = [], []
node = {'node_cpu_sec': '', 'softirq_cpu_sec': '', 'k6_cpu_sec': '', 'freq_ghz': '', 'temp_max_c': ''}
part = 0
mem_rows = []
if a is not None:
    w = int(round(win))
    SEL = f'namespace="{NS}",container!="",container!="POD"'
    raw = q(f'container_cpu_usage_seconds_total{{{SEL}}}[{w}s]', b)
    thp = q(f'container_cpu_cfs_throttled_periods_total{{{SEL}}}[{w}s]', b)
    alp = q(f'container_cpu_cfs_periods_total{{{SEL}}}[{w}s]', b)
    one = lambda r, f=lambda x: x: round(f(float(r[0]['value'][1])), 3) if r else ''
    node = {'node_cpu_sec': one(q(f'sum(increase(node_cpu_seconds_total{{mode!="idle"}}[{w}s]))', b)),
            'softirq_cpu_sec': one(q(f'sum(increase(node_cpu_seconds_total{{mode="softirq"}}[{w}s]))', b)),
            'k6_cpu_sec': one(q(f'sum(increase(container_cpu_usage_seconds_total{{namespace="{NS}",pod=~"k6rho.*",container!="",container!="POD"}}[{w}s]))', b)),
            'freq_ghz': one(q(f'avg(avg_over_time(node_cpu_scaling_frequency_hertz[{w}s]))', b), lambda x: x / 1e9),
            'temp_max_c': one(q(f'max(max_over_time(node_hwmon_temp_celsius[{w}s]))', b))}
    if '' in (node['node_cpu_sec'], node['softirq_cpu_sec']):
        status.append('prom_node_failed')
    if raw is None:
        status.append('prom_cpu_failed')
        raw = []
    # コンテナ別のメモリの最大 (アヌビス 2-8: DB の状態)。namespace 別の CPU 秒は 2026-12-17 ユーザ「不要」で外した
    memr = q(f'max_over_time(container_memory_working_set_bytes{{{SEL}}}[{w}s])', b) or []
    mm = collections.defaultdict(list)
    for r in memr:
        mm[(dep_of(r['metric'].get('pod', '?')), r['metric'].get('container', '?'))].append(float(r['value'][1]) / 2**20)
    mem_rows = [[d, c, len(v), round(max(v), 1)] for (d, c), v in sorted(mm.items())]

    def deltas(res):
        out = {}
        for r in res or []:
            v = sorted((float(t), float(x)) for t, x in r['values'])
            if len(v) >= 2:
                out[(r['metric'].get('pod'), r['metric'].get('container'))] = v[-1][1] - v[0][1]
        return out
    TH, AP = deltas(thp), deltas(alp)
    agg = collections.defaultdict(lambda: {'pods': 0, 'invalid': 0, 'mc': [], 'partial': 0, 'thr': []})
    for r in raw:
        pod, cont = r['metric'].get('pod', '?'), r['metric'].get('container', '?')
        dp = dep_of(pod)
        xs = sorted((float(t), float(v)) for t, v in r['values'])
        for t, v in xs:
            raw_rows.append([phase, cyc, arm, order, mix, dp, cont, pod, round(t, 3), round(t - a, 3), v])
        g = agg[(dp, cont)]
        if len(xs) < 2 or xs[-1][0] <= xs[0][0] or any(y[1] < x[1] for x, y in zip(xs, xs[1:])):
            g['invalid'] += 1
            continue
        g['pods'] += 1
        (ta, va), (tb, vb) = xs[0], xs[-1]
        g['mc'].append(1000 * (vb - va) / (tb - ta))
        if ta - a > 20 or b - tb > 20:
            g['partial'] += 1
        if AP.get((pod, cont), 0) > 0:
            g['thr'].append(100 * TH.get((pod, cont), 0) / AP[(pod, cont)])
    for (dp, cont), g in sorted(agg.items()):
        mean = sum(g['mc']) / len(g['mc']) if g['mc'] else 0
        bal = round(max(g['mc']) / mean, 3) if len(g['mc']) > 1 and mean > 0 else ''
        cpu_rows.append([dp, cont, g['pods'], g['invalid'], g['partial'], bal, round(max(g['thr']), 1) if g['thr'] else 0])
        if dp in LOGIC:
            part += g['partial']
            if g['invalid']:
                status.append(f'invalid_pods:{dp}/{cont}={g["invalid"]}')
    if part:
        status.append(f'partial_pods={part}')

if pend_in_win:
    status.append('pending_in_window')
if E('RESTARTED', '').strip():
    status.append('restarted:' + '|'.join(E('RESTARTED').split()))
fok = E('FRAMES_OK', '')
if fok != '1':
    status.append('frames_not_ok')
kimg = E('K6_IMAGE_ID', '')
kok = 1 if kimg and E('K6_IMAGE_WANT', '') and kimg.endswith(E('K6_IMAGE_WANT')) else 0
if not kok:
    status.append('k6_image_mismatch')
loc = E('LOCALHOST', '').split()
loc_ok = '' if not AD['localhost'] else (1 if loc and all(int(x.split(':')[-1]) > 0 for x in loc) and len(loc) == len(AD['localhost']) else 0)
if loc_ok == 0:
    status.append('localhost_not_seen')
pst = ';'.join(status) or 'ok'

ach = [K['u_achieved'], K['c_achieved']]
eff = round(sum(x for x in ach if x != '') / res_avg, 2) if res_avg not in ('', 0) else ''
HEAD = (['phase', 'cycle', 'arm', 'order', 'mix', 'u_target', 'c_target', 'seed', 'start_replicas']
        + [f'{p}_{col}' for p in 'uc' for _, col in KEYS] + ['posts_before', 'posts_after']
        + [f'{s}_{x}' for s in PAIR for x in ('tavg', 'mode', 'min', 'max', 'where')]
        + ['replicas_tavg_all', 'replicas_at_window_start', 'replicas_changed_in_window', 'timeline_samples',
           'running_cores', 'pending_cores', 'reserved_core_sec', 'pending_core_sec', 'reserved_avg_cores', 'eff_req_per_reserved_core']
        + ['cpu_partial_pods', 'node_cpu_sec', 'softirq_cpu_sec', 'k6_cpu_sec', 'freq_ghz', 'temp_max_c',
           'cool_wait_s', 'temp_start_c', 'start_ok', 'frames_ok', 'k6_image_ok', 'localhost_ok', 'localhost_conns',
           'pending_in_window', 'failedscheduling_events', 'win_from', 'win_to', 'point_status'])
row = ([phase, cyc, arm, order, mix, ru, rc, seed, start_rep] + [K[f'{p}_{col}'] for p in 'uc' for _, col in KEYS] + [pb, pa]
       + pair_cols + [repl_str, at_start, changed, nsamp, run_end, pend_end, res_sec, pend_sec, res_avg, eff]
       + [part, node['node_cpu_sec'], node['softirq_cpu_sec'], node['k6_cpu_sec'], node['freq_ghz'], node['temp_max_c'],
          E('COOL_WAIT', ''), E('TEMP_START', ''), start_ok, fok, kok, loc_ok, ' '.join(loc),
          pend_in_win, failsched, round(a, 3) if a else '', round(b, 3) if b else '', pst])
assert len(HEAD) == len(row), (len(HEAD), len(row))
KEYC = ['phase', 'cycle', 'arm', 'order', 'mix']
key = [phase, cyc, arm, order, mix]
f, wr = opn(os.path.join(OUT, 'results.csv'), HEAD)
with f:
    wr.writerow(row)
f, wr = opn(os.path.join(OUT, 'replicas-all.csv'), KEYC + ['deploy', 'samples', 'tavg', 'mode', 'min', 'max', 'at_window_start', 'changed_in_window'])
with f:
    for r in rep_rows:
        wr.writerow(key + r)
f, wr = opn(os.path.join(OUT, 'cpu-all.csv'), KEYC + ['deploy', 'container', 'pods_valid', 'pods_invalid', 'pods_partial', 'pod_max_over_mean', 'throttle_pct_max'])
with f:
    for r in cpu_rows:
        wr.writerow(key + r)
f, wr = opn(os.path.join(OUT, 'mem-all.csv'), KEYC + ['deploy', 'container', 'pods', 'mem_max_MB'])
with f:
    for r in mem_rows:
        wr.writerow(key + r)
f, wr = opn(os.path.join(OUT, 'cpu-raw.csv'), ['phase', 'cycle', 'arm', 'order', 'mix', 'deploy', 'container', 'pod', 't_unix', 't_off', 'cpu_seconds_total'])
with f:
    wr.writerows(raw_rows)
f, wr = opn(os.path.join(OUT, 'results-times.csv'), KEYC + ['k6_start', 'k6_meas_from', 'k6_meas_to', 'win_from', 'win_to', 'win_s', 'point_status'])
with f:
    if k6s is not None:
        wr.writerow(key + [round(k6s / 1000, 3), round(k6s / 1000 + warm, 3), round(k6s / 1000 + warm + meas, 3), round(a, 3), round(b, 3), round(win, 3), pst])
    else:
        wr.writerow(key + [''] * 6 + [pst])

fmt = lambda x: '-' if x in ('', None) else (f'{x:.1f}' if isinstance(x, float) else str(x))
print(f'  -> U {fmt(K["u_achieved"])}/{ru} C {fmt(K["c_achieved"])}/{rc} 回/s  取りこぼし(窓) U={fmt(K["u_dropped_win"])} C={fmt(K["c_dropped_win"])}'
      f'  p50 U={fmt(K["u_p50"])} C={fmt(K["c_p50"])} ms  投稿 {pb}→{pa}')
print(f'     台数(窓の時間平均): {repl_str}  窓の中で変化: [{changed}]  記録 {nsamp} 個  start_ok={start_ok} frames_ok={fok} k6像={kok} localhost={loc_ok} {" ".join(loc)}')
print(f'     予約(窓平均)={fmt(res_avg)} コア  ノード={fmt(node["node_cpu_sec"])} s softirq={fmt(node["softirq_cpu_sec"])} s k6={fmt(node["k6_cpu_sec"])} s'
      f'  {fmt(node["freq_ghz"])} GHz {fmt(node["temp_max_c"])}℃  status={pst}')
