#!/usr/bin/env python3
"""run_coloc2.sh の記録係から呼ばれ、HPA・Deployment・Pod の今の状態を hpa-timeline.csv の行にして標準出力へ出す (2026-12-16、coloc-sn1 版を全 Deployment に広げた)。

標準入力: `kubectl get hpa,deploy,pods -n sn-test -o json`。引数: ラベル (cycle,arm,order,mix。点の外は ",,,idle")。
出力 1 行 = 1 回の記録 × Deployment × コンテナ (全 Deployment。OB の sample_hpa.py と同じく、HPA の無い Deployment も 1 行 (container 空))。
列: t_unix,time,cycle,arm,order,mix,deploy,container,spec_replicas,ready_replicas,hpa_exists,hpa_current,hpa_desired,hpa_util_pct,
    pending_pods,pending_ns_total,ns_running_cores,ns_pending_cores
  hpa_util_pct = HPA がそのコンテナについて見ていた利用率 [%] (status.currentMetrics)
  pending_pods = その Deployment の「ノードに載れていない」Pod 数 (condition PodScheduled=False。k6・promq は除く)。pending_ns_total = namespace 全体
  ns_running_cores / ns_pending_cores = namespace の Running / Pending (phase) の Pod の requests.cpu の合計 [コア] (k6・promq を除く。init コンテナは数えない。
    OB の sample_hpa.py と同じ定義)。予約枠の窓平均はこれから出す。
使い方: kubectl get hpa,deploy,pods -n sn-test -o json | python3 hpa_sample.py "1,sep,3,U400C100" >> hpa-timeline.csv
"""
import sys, json, time, re, csv

label = ((sys.argv[1] if len(sys.argv) > 1 else ',,,').split(',') + ['', '', '', ''])[:4]
try:
    d = json.load(sys.stdin)
except Exception:
    sys.exit(0)
t = time.time()


def cpu_m(s):
    if not s:
        return 0.0
    s = str(s)
    return float(s[:-1]) if s.endswith('m') else float(s) * 1000


hpa, dep, pend = {}, {}, {}
pend_ns, run_m, pend_m = 0, 0.0, 0.0
for it in d.get('items', []):
    kind, name = it.get('kind'), it.get('metadata', {}).get('name', '?')
    if kind == 'HorizontalPodAutoscaler':
        st = it.get('status', {})
        mets = {}
        for m in (st.get('currentMetrics') or []):
            cr = m.get('containerResource') or {}
            if cr:
                mets[cr.get('container')] = (cr.get('current') or {}).get('averageUtilization')
        want = [m.get('containerResource', {}).get('container') for m in it.get('spec', {}).get('metrics', [])]
        hpa[it['spec']['scaleTargetRef']['name']] = (st.get('currentReplicas'), st.get('desiredReplicas'), mets, want)
    elif kind == 'Deployment':
        dep[name] = (it.get('spec', {}).get('replicas'), it.get('status', {}).get('readyReplicas') or 0,
                     [c['name'] for c in it['spec']['template']['spec']['containers']])
    elif kind == 'Pod':
        if name.startswith(('k6rho', 'promq')):
            continue
        st = it.get('status', {})
        unsched = any(c.get('type') == 'PodScheduled' and c.get('status') == 'False' for c in (st.get('conditions') or []))
        m = re.match(r'^(.*)-[a-z0-9]{8,10}-[a-z0-9]{5}$', name)
        if unsched:
            pend_ns += 1
            if m:
                pend[m.group(1)] = pend.get(m.group(1), 0) + 1
        tot = sum(cpu_m(((c.get('resources') or {}).get('requests') or {}).get('cpu')) for c in it.get('spec', {}).get('containers') or [])
        if st.get('phase') == 'Running':
            run_m += tot
        elif st.get('phase') == 'Pending':
            pend_m += tot
w = csv.writer(sys.stdout, lineterminator='\n')
ts = [int(t), time.strftime('%Y-%m-%dT%H:%M:%S%z', time.localtime(t))] + label
for n in sorted(dep):
    spec, ready, conts = dep[n]
    h = hpa.get(n)
    for c in (h[3] if h else ['']):
        u = h[2].get(c) if h else None
        w.writerow(ts + [n, c, spec, ready, 1 if h else 0,
                         '' if not h or h[0] is None else h[0], '' if not h or h[1] is None else h[1], '' if u is None else u,
                         pend.get(n, 0), pend_ns, round(run_m / 1000, 3), round(pend_m / 1000, 3)])
