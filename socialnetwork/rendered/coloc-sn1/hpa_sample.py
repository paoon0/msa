#!/usr/bin/env python3
"""run_coloc.sh の記録係から呼ばれ、HPA・Deployment・Pod の今の状態を hpa-timeline.csv の行にして標準出力へ出す (2026-12-14)。

標準入力: `kubectl get hpa,deploy,pods -n sn-test -o json` の出力。引数: ラベル (cycle,arm,order,mix。点の外は ",,,idle" など)。
出力 1 行 = 1 回の記録 × Deployment (nginx-thrift・compose-post-service・home-timeline-service の 3 つ。他の 10 サービスは 1 台固定なので録らない)。
列: t_unix,time,cycle,arm,order,mix,deploy,spec_replicas,ready_replicas,hpa_exists,hpa_current,hpa_desired,util_nginx,util_compose,util_htl,pending_pods,pending_ns_total
  hpa_current / hpa_desired = HPA の status.currentReplicas / desiredReplicas (HPA が無ければ空)
  util_nginx / util_compose / util_htl = その HPA が見ていたコンテナ別の利用率 [%] (コンテナ nginx-thrift / compose-post-service / home-timeline-service。その指標が無ければ空)
  pending_pods = その Deployment の「ノードに載れていない」Pod 数 = condition PodScheduled=False の Pod (k6・promq は除く)。
    コンテナ作成中・イメージ取得中の Pod (PodScheduled=True) は数えない (2026-12-14 に Phase=Pending から変更。OB の中 1 の指摘と同じ)。pending_ns_total = namespace 全体
  ※ 台数の時間平均は coloc_point.py が hpa_current から計算する (OB の loss-counting-time-average と同じ: 15 秒ごとの current の平均)。
時刻 t_unix は JSON を受け取った直後の時刻 (kubectl の取得から約 1 秒以内)。JSON が読めなければ何も出さない。
使い方: kubectl get hpa,deploy,pods -n sn-test -o json | python3 hpa_sample.py "1,sep,3,U400C100" >> hpa-timeline.csv
"""
import sys, json, time, re, csv

label = (sys.argv[1] if len(sys.argv) > 1 else ',,,').split(',')
label = (label + ['', '', '', ''])[:4]
try:
    d = json.load(sys.stdin)
except Exception:
    sys.exit(0)
t = time.time()
DEPS = ['nginx-thrift', 'compose-post-service', 'home-timeline-service']
hpa, dep, pend, pend_ns = {}, {}, {}, 0
for it in d.get('items', []):
    kind, name = it.get('kind'), it.get('metadata', {}).get('name', '?')
    if kind == 'HorizontalPodAutoscaler':
        st = it.get('status', {})
        mets = {}
        for m in (st.get('currentMetrics') or []):
            cr = m.get('containerResource') or {}
            if cr:
                mets[cr.get('container')] = (cr.get('current') or {}).get('averageUtilization')
        hpa[name] = (st.get('currentReplicas'), st.get('desiredReplicas'), mets)
    elif kind == 'Deployment':
        dep[name] = (it.get('spec', {}).get('replicas'), it.get('status', {}).get('readyReplicas') or 0)
    elif kind == 'Pod':
        unsched = any(c.get('type') == 'PodScheduled' and c.get('status') == 'False' for c in (it.get('status', {}).get('conditions') or []))
        if unsched and not name.startswith(('k6rho', 'promq')):
            pend_ns += 1
            m = re.match(r'^(.*)-[a-z0-9]{8,10}-[a-z0-9]{5}$', name)
            if m:
                pend[m.group(1)] = pend.get(m.group(1), 0) + 1
w = csv.writer(sys.stdout, lineterminator='\n')
for n in DEPS:
    if n not in dep:
        continue
    spec, ready = dep[n]
    h = hpa.get(n)
    w.writerow([int(t), time.strftime('%Y-%m-%dT%H:%M:%S%z', time.localtime(t))] + label + [
        n, spec, ready, 1 if h else 0, h[0] if h and h[0] is not None else '', h[1] if h and h[1] is not None else '',
        h[2].get('nginx-thrift', '') if h and h[2].get('nginx-thrift') is not None else '',
        h[2].get('compose-post-service', '') if h and h[2].get('compose-post-service') is not None else '',
        h[2].get('home-timeline-service', '') if h and h[2].get('home-timeline-service') is not None else '',
        pend.get(n, 0), pend_ns])
