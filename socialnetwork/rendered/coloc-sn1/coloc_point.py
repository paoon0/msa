#!/usr/bin/env python3
"""run_coloc.sh から呼ばれ、1 点ぶんの記録を results.csv に書く (2026-12-14。rho-sn/write_point.py を coloc-sn1 用に作り直した。直接は使わない)。

引数: OUT cycle arm order mix seed start_replicas u c k6log posts_before posts_after warm meas
  OUT = 出力フォルダ。results.csv (1 行 = 1 点)、cpu-all.csv (1 行 = 1 点 × 1 Deployment × 1 コンテナ)、cpu-raw.csv (生の CPU 累計)、
  results-times.csv (k6 の開始・窓の時刻) を追記する (どれも BOM 付き。無ければ見出しを書く)。
計測窓 = k6 の開始 + WARM + 10 s 〜 k6 の開始 + WARM + MEAS − 10 s (rho-sn の write_point.py と同じ。計測の両端 10 s 内側)。
台数 = hpa-timeline.csv の、この点のラベルで窓の中に入る記録の hpa_current の時間平均・最頻値・最小・最大 (15 秒ごと。HPA が無い Deployment は spec)。
  アームは sep / coloc-compose / coloc-htl。sep: nginx = Deployment nginx-thrift、compose、htl = それぞれの Deployment。
  同居アーム: pod = Deployment nginx-thrift (同居 Pod の台数)。coloc-compose は htl を、coloc-htl は compose を単独 Deployment として別に持つ。
  時間平均 = 窓の中の記録の単純平均 (記録間隔が一定なので OB の loss-counting-time-average と同じ数え方)。最頻値は同数なら空欄にして point_status に mode_tie:<対象> (小さい方を取らない)。
  ※ current_replicas は Ready でない / Pending の Pod も数える (OB と同じ)。
CPU [m] = 窓の中の生カウンタ (container_cpu_usage_seconds_total) を、Pod ごとに「窓の中の最初と最後の記録の差 ÷ その 2 つの記録の時刻差 (自分の tb − ta)」× 1000 にして、
  Pod を足す (rho-sn/cpu_window.py・OB の measure-mix-cpu.sh と同じ式。2026-12-14 ユーザ決定)。rate() は使わない。
  ※ 以前の docstring の「窓全体の長さで割る」は取り下げた。「rate() の端の過小を避けた」とも書いていたが、ここでの対策は rate() を使わないことだけで、
    Pod ごとの時間差で割る式は OB・rho-sn と同じ (その分の端のずれは同じだけ残る)。
  窓の途中で現れた・消えた Pod (最初の記録が窓の始め a より 20 s 超遅い、または最後の記録が窓の終わり b より 20 s 超早い) も同じ式で足すが、
  印を付ける: cpu-all.csv の pods_partial、results.csv の cpu_partial_pods (nginx・compose・htl のコンテナのみ)、point_status の partial_pods=N。
  この式は部分的にしかいなかった Pod の CPU を「その間の平均」として足すので、台数が窓の中で増減した点の合計は、その Pod が窓の全体にいた場合の値になる (過大)。
  コンテナ名ごとの合計: cpu_nginx_mc = コンテナ nginx-thrift、cpu_compose_mc = コンテナ compose-post-service、cpu_htl_mc = コンテナ home-timeline-service (同居・単独とも)。
  巻き戻り (再起動) のある Pod は invalid として合計から外し、数を残す。
Pending: timeline の窓の中で pending_ns_total > 0 の記録があるか、FailedScheduling イベントが k6 開始以後にあれば pending_in_window = 1 (止めず印だけ)。
Prometheus へは Pod promq (namespace sn-tools、run_coloc.sh が用意) の中から curl で問い合わせる。
点を黙って落とさない: k6 の要約や Prometheus が取れなくても行を残し、point_status に理由を書く。
"""
import sys, os, re, json, csv, collections, subprocess, time, datetime

(OUT, cyc, arm, order, mix, seed, start_rep, ru, rc, k6log, pb, pa, warm, meas) = sys.argv[1:15]
ru, rc, warm, meas = int(ru), int(rc), int(warm), int(meas)
NS = 'sn-test'
PROM = 'http://prometheus-grafana-kube-pr-prometheus.monitoring.svc:9090/api/v1/query'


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
    m = re.match(r'^(.*)-[a-z0-9]{5}$', pod)   # Job の Pod (k6rho-xxxxx)
    return m.group(1) if m else pod


def mode_of(xs):
    """最頻値。最多が同数のときは None (小さい方を取らない。呼び出し側で印を付ける)"""
    c = collections.Counter(xs)
    top = max(c.values())
    ms = [k for k, v in c.items() if v == top]
    return ms[0] if len(ms) == 1 else None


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
    for k in ('achieved', 'dropped_win', 'failed_rate_win', 'p50_ms', 'p95_ms', 'p99_ms'):
        K[f'{p}_{k}'] = x.get(k, '')
    if summ is not None and (ru if p == 'u' else rc) > 0 and s not in summ:
        status.append(f'{p}_summary_missing')
# 取りこぼし・失敗の印 (OB と同じ 1% 基準: 窓の取りこぼしが 目標 × 窓の長さ の 1% 超)
for p, tgt in (('u', ru), ('c', rc)):
    v = K[f'{p}_dropped_win']
    if v != '' and tgt > 0 and v > 0.01 * tgt * meas:
        status.append(f'{p}_dropped_over_1pct')
    v = K[f'{p}_failed_rate_win']
    if v != '' and v > 0.01:
        status.append(f'{p}_failed_over_1pct')

# ---- 窓の時刻 ----
a = b = None
if k6s is not None:
    a = k6s / 1000 + warm + 10
    b = k6s / 1000 + warm + meas - 10

# ---- 台数 (hpa-timeline.csv) ----
TL = os.path.join(OUT, 'hpa-timeline.csv')
rep = {'nginx-thrift': [], 'compose-post-service': [], 'home-timeline-service': []}
pend_in_win = 0
nsamp = 0
if a is not None and os.path.exists(TL):
    with open(TL, encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            if (r['cycle'], r['arm'], r['order'], r['mix']) != (cyc, arm, order, mix):
                continue
            t = float(r['t_unix'])
            if not (a <= t <= b):
                continue
            cur = r['hpa_current'] if r['hpa_current'] != '' else r['spec_replicas']
            if cur == '' or cur is None:
                continue
            rep[r['deploy']].append(int(float(cur)))
            if r['deploy'] == 'nginx-thrift':
                nsamp += 1
                if r['pending_ns_total'] not in ('', '0'):
                    pend_in_win = 1
elif a is not None:
    status.append('timeline_missing')
if a is not None and nsamp < 8:
    status.append(f'timeline_samples={nsamp}')


ties = []


def stats(xs, name=''):
    if not xs:
        return ['', '', '', '']
    m = mode_of(xs)
    if m is None:
        ties.append(name)
    return [round(sum(xs) / len(xs), 3), '' if m is None else m, min(xs), max(xs)]


E4 = ['', '', '', '']
# 台数の置き場: sep = nginx / compose / htl の 3 つ。coloc-compose = pod (nginx-thrift Deployment = nginx+compose) + htl。coloc-htl = pod (nginx+htl) + compose
R_nginx = stats(rep['nginx-thrift'], 'nginx') if arm == 'sep' else E4
R_pod = E4 if arm == 'sep' else stats(rep['nginx-thrift'], 'pod')
R_compose = E4 if arm == 'coloc-compose' else stats(rep['compose-post-service'], 'compose')
R_htl = E4 if arm == 'coloc-htl' else stats(rep['home-timeline-service'], 'htl')

if ties:
    status.append('mode_tie:' + ','.join(ties))

# ---- FailedScheduling イベント (k6 開始以後) ----
failsched = ''
if k6s is not None:
    try:
        out = subprocess.run(['kubectl', 'get', 'events', '-n', NS, '--field-selector', 'reason=FailedScheduling', '-o', 'json'],
                             capture_output=True, text=True, timeout=60).stdout
        n = 0
        for e in json.loads(out).get('items', []):
            ts = e.get('lastTimestamp') or e.get('eventTime') or e.get('metadata', {}).get('creationTimestamp')
            if ts and datetime.datetime.fromisoformat(ts.replace('Z', '+00:00')).timestamp() >= k6s / 1000:
                n += 1
        failsched = n
        if n:
            pend_in_win = 1
    except Exception:
        status.append('events_failed')

# ---- CPU (Prometheus) ----
cpu_rows, raw_rows = [], []
node = {'node_cores': '', 'freq_ghz': '', 'temp_max_c': ''}
cpu_n = cpu_c = cpu_h = ''
part = ''
if a is not None:
    w = int(round(b - a))
    SEL = f'namespace="{NS}",container!="",container!="POD"'
    raw = q(f'container_cpu_usage_seconds_total{{{SEL}}}[{w}s]', b)
    nod = q(f'sum(rate(node_cpu_seconds_total{{mode!="idle"}}[{w}s]))', b)
    frq = q(f'avg(avg_over_time(node_cpu_scaling_frequency_hertz[{w}s]))', b)
    tmp = q(f'max(max_over_time(node_hwmon_temp_celsius[{w}s]))', b)
    if raw is None:
        status.append('prom_cpu_failed')
        raw = []
    one = lambda r, f: round(f(float(r[0]['value'][1])), 3) if r else ''
    node = {'node_cores': one(nod, lambda x: x), 'freq_ghz': one(frq, lambda x: x / 1e9), 'temp_max_c': one(tmp, lambda x: x)}
    agg = collections.defaultdict(lambda: {'pods': 0, 'invalid': 0, 'mc': 0.0, 'partial': 0})
    for r in raw:
        pod, cont = r['metric'].get('pod', '?'), r['metric'].get('container', '?')
        dp = dep_of(pod)
        xs = sorted((float(t), float(v)) for t, v in r['values'])
        for t, v in xs:
            raw_rows.append([cyc, arm, order, mix, dp, cont, pod, round(t, 3), round(t - a, 3), v])
        g = agg[(dp, cont)]
        if len(xs) < 2 or xs[-1][0] <= xs[0][0] or any(y[1] < x[1] for x, y in zip(xs, xs[1:])):
            g['invalid'] += 1
            continue
        g['pods'] += 1
        (ta, va), (tb, vb) = xs[0], xs[-1]
        g['mc'] += 1000 * (vb - va) / (tb - ta)         # Pod ごとに自分の時刻差で割る (cpu_window.py と同じ)
        if ta - a > 20 or b - tb > 20:
            g['partial'] += 1
    for (dp, cont), g in sorted(agg.items()):
        cpu_rows.append([dp, cont, g['pods'], g['invalid'], round(g['mc'], 1), g['partial']])
    byc = collections.defaultdict(float)
    inv = part = 0
    for dp, cont, pods, invalid, mc, partial in cpu_rows:
        byc[cont] += mc
        if dp in ('nginx-thrift', 'compose-post-service', 'home-timeline-service'):
            inv += invalid
            part += partial
    cpu_n, cpu_c, cpu_h = (round(byc.get(k, 0.0), 1) for k in ('nginx-thrift', 'compose-post-service', 'home-timeline-service'))
    if inv:
        status.append(f'invalid_pods={inv}')
    if part:
        status.append(f'partial_pods={part}')
    if not any(r[1] == 'nginx-thrift' for r in cpu_rows):
        status.append('cpu_nginx_missing')

if pend_in_win:
    status.append('pending_in_window')
if os.environ.get('RESTARTED', '').strip():
    status.append('restarted:' + '|'.join(os.environ['RESTARTED'].split()))
pst = ';'.join(status) or 'ok'

# ---- 書き出し ----
HEAD = ['cycle', 'arm', 'order', 'mix', 'u_target', 'c_target', 'seed', 'start_replicas',
        'u_achieved', 'c_achieved', 'u_dropped_win', 'c_dropped_win', 'u_failed_rate_win', 'c_failed_rate_win',
        'u_p50', 'u_p95', 'u_p99', 'c_p50', 'c_p95', 'c_p99', 'posts_before', 'posts_after',
        'nginx_tavg', 'nginx_mode', 'nginx_min', 'nginx_max', 'compose_tavg', 'compose_mode', 'compose_min', 'compose_max', 'htl_tavg', 'htl_mode', 'htl_min', 'htl_max',
        'pod_tavg', 'pod_mode', 'pod_min', 'pod_max', 'timeline_samples',
        'cpu_nginx_mc', 'cpu_compose_mc', 'cpu_htl_mc', 'cpu_partial_pods', 'node_cores', 'freq_ghz', 'temp_max_c',
        'pending_in_window', 'failedscheduling_events', 'win_from', 'win_to', 'point_status']
row = [cyc, arm, order, mix, ru, rc, seed, start_rep,
       K['u_achieved'], K['c_achieved'], K['u_dropped_win'], K['c_dropped_win'], K['u_failed_rate_win'], K['c_failed_rate_win'],
       K['u_p50_ms'], K['u_p95_ms'], K['u_p99_ms'], K['c_p50_ms'], K['c_p95_ms'], K['c_p99_ms'], pb, pa] \
    + R_nginx + R_compose + R_htl + R_pod + [nsamp, cpu_n, cpu_c, cpu_h, part, node['node_cores'], node['freq_ghz'], node['temp_max_c'],
                                      pend_in_win, failsched, round(a, 3) if a else '', round(b, 3) if b else '', pst]
assert len(HEAD) == len(row), (len(HEAD), len(row))
f, wr = opn(os.path.join(OUT, 'results.csv'), HEAD)
with f:
    wr.writerow(row)
f, wr = opn(os.path.join(OUT, 'cpu-all.csv'), ['cycle', 'arm', 'order', 'mix', 'deploy', 'container', 'pods_valid', 'pods_invalid', 'cpu_mc', 'pods_partial'])
with f:
    for r in cpu_rows:
        wr.writerow([cyc, arm, order, mix] + r)
f, wr = opn(os.path.join(OUT, 'cpu-raw.csv'), ['cycle', 'arm', 'order', 'mix', 'deploy', 'container', 'pod', 't_unix', 't_off', 'cpu_seconds_total'])
with f:
    wr.writerows(raw_rows)
f, wr = opn(os.path.join(OUT, 'results-times.csv'), ['cycle', 'arm', 'order', 'mix', 'k6_start', 'k6_meas_from', 'k6_meas_to', 'win_from', 'win_to', 'point_status'])
with f:
    if k6s is not None:
        wr.writerow([cyc, arm, order, mix, round(k6s / 1000, 3), round(k6s / 1000 + warm, 3), round(k6s / 1000 + warm + meas, 3), round(a, 3), round(b, 3), pst])
    else:
        wr.writerow([cyc, arm, order, mix] + [''] * 5 + [pst])

# ---- 画面 (ログ) ----
fmt = lambda x: '-' if x in ('', None) else (f'{x:.1f}' if isinstance(x, float) else str(x))
print(f'  -> U {fmt(K["u_achieved"])}/{ru} C {fmt(K["c_achieved"])}/{rc} 回/s  取りこぼし(窓) U={fmt(K["u_dropped_win"])} C={fmt(K["c_dropped_win"])}'
      f'  p50 U={fmt(K["u_p50_ms"])} C={fmt(K["c_p50_ms"])} ms  投稿 {pb}→{pa}')
print(f'     台数(窓の時間平均/最頻/最小-最大): nginx={fmt(R_nginx[0])}/{fmt(R_nginx[1])}/{fmt(R_nginx[2])}-{fmt(R_nginx[3])}'
      f' compose={fmt(R_compose[0])}/{fmt(R_compose[1])}/{fmt(R_compose[2])}-{fmt(R_compose[3])}'
      f' htl={fmt(R_htl[0])}/{fmt(R_htl[1])}/{fmt(R_htl[2])}-{fmt(R_htl[3])}'
      f' 同居Pod={fmt(R_pod[0])}/{fmt(R_pod[1])}/{fmt(R_pod[2])}-{fmt(R_pod[3])}  (記録 {nsamp} 個)')
print(f'     CPU nginx={fmt(cpu_n)} m compose={fmt(cpu_c)} m htl={fmt(cpu_h)} m  ノード={node["node_cores"]} コア 周波数={node["freq_ghz"]} GHz 温度={node["temp_max_c"]}℃  status={pst}')
