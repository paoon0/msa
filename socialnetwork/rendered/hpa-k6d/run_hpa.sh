#!/bin/bash
# hpa-k6d: SN の全体 HPA (2026-12-03、ユーザ指示「やってみよう」「max五台くらいになるようにしてほしい」「スケール出来るのは、13台じゃなかったっけ」)。
# スケールできる 13 サービスに HPA (CPU 60%・1〜8 台、sn-hpa13.yaml)。予約枠 = 800 回/s・公式配合での CPU ÷ 3 (最低 20m、sn-test-hpa5.yaml)
#   → 800 回/s で各サービス約 5 台の見込み。CPU limits 12800m、CLOSE_EVERY=20、配合 60:30:10 固定。
# 負荷は RATES を順に 4 分ずつ、間に 60 秒休み。取りこぼしがあっても止めずに全段回す (HPA の増え方を見るため)。
# 出力: steps.csv (段ごとの k6 要約・ノード使用量)、replicas.csv (段の終わりの台数)、hpa-timeline.csv (15 秒ごと)、k6-<rate>.log
# 前提: setup80.sh で SETUP OK になっていること (この中で HPA を apply する)
cd "$(dirname "$0")"
RATES=${RATES:-"200 400 600 800"}
kubectl apply -n sn-test -f sn-hpa13.yaml >/dev/null && echo "hpa applied $(date -Is)"
sleep 60   # HPA が最初の利用率を取るまで待つ
(kubectl port-forward -n monitoring svc/prometheus-grafana-kube-pr-prometheus 9091:9090 > pf-prom.log 2>&1 &); sleep 4
nohup ./watch.sh ./hpa-timeline.csv $(( $(echo $RATES | wc -w) * 300 + 120 )) > /dev/null 2>&1 &
echo "rate,start,end,reqs,reqs_per_s,dropped,dropped_pct,failed_pct,p50_ms,p90_ms,p95_ms,node_cpu_cores,node_cpu_pct,node_mem_pct,top_container,top_cpu_m,top_throttle_pct" > steps.csv
echo "rate,time,deploy,replicas" > replicas.csv
kubectl create configmap k6-cap -n sn-test --from-file=mixed.js --dry-run=client -o yaml | kubectl apply -f - >/dev/null
for R in $RATES; do
  kubectl delete job k6cap -n sn-test --ignore-not-found --wait=true >/dev/null
  t0=$(date -Is)
  sed -e "s/__RATE__/$R/" -e "s/__PH__/0.60/" -e "s/__PU__/0.30/" k6-job.tmpl.yaml | kubectl apply -n sn-test -f - >/dev/null
  until [ -n "$(kubectl get job k6cap -n sn-test -o jsonpath='{.status.succeeded}{.status.failed}' 2>/dev/null)" ]; do sleep 10; done
  t1=$(date -Is)
  kubectl get hpa -n sn-test -o jsonpath='{range .items[*]}{.metadata.name},{.status.currentReplicas}{"\n"}{end}' | sed "s/^/$R,$t1,/" >> replicas.csv
  kubectl logs -n sn-test job/k6cap > k6-$R.log 2>&1
  python3 - "$R" "$t0" "$t1" k6-$R.log >> steps.csv <<'P'
import sys,re
R,t0,t1,f=sys.argv[1:]; s=open(f).read()
def num(pat):
    m=re.search(pat,s); return m.group(1) if m else ''
def ms(x):
    if not x: return ''
    m=re.match(r'([\d.]+)(µs|ms|s|m)$',x); v=float(m.group(1)); return '%.1f'%(v*{'µs':1e-3,'ms':1,'s':1e3,'m':6e4}[m.group(2)])
reqs=num(r'http_reqs\.+: (\d+)'); rps=num(r'http_reqs\.+: \d+\s+([\d.]+)/s'); dr=num(r'dropped_iterations\.+: (\d+)') or '0'
fail=num(r'http_req_failed\.+: ([\d.]+)%')
dur=re.search(r'http_req_duration\.+: avg=\S+\s+min=\S+\s+med=(\S+)\s+max=\S+\s+p\(90\)=(\S+)\s+p\(95\)=(\S+)',s)
p50,p90,p95=(ms(x) for x in dur.groups()) if dur else ('','','')
dp='%.2f'%(100*int(dr)/(int(R)*240))
print(f'{R},{t0},{t1},{reqs},{rps},{dr},{dp},{fail},{p50},{p90},{p95}')
P
  sed -i '$ s/$/,'"$(python3 nodeuse.py "$t1")"'/' steps.csv
  tail -1 steps.csv
  sleep 60
done
kubectl delete job k6cap -n sn-test --ignore-not-found >/dev/null
ps -eo pid,args | awk '/[k]ubectl port-forward -n monitoring svc\/prometheus-grafana-kube-pr-prometheus 9091/{print $1}' | xargs -r kill
echo "DONE $(date -Is)"
