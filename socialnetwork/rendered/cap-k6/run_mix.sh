#!/bin/bash
# SN 容量の段階試験 (2026-12-02、ユーザ指示「全体的に枠を大きくして、どれくらいの負荷まで耐えるかを調べてほしい」
#   →「一旦limitを上げてほしい…HPAは外して1台固定で」)。
# 1 台固定・HPA 無し・CPU limits 4000m (requests 100m のまま)・CLOSE_EVERY=20。RATES を順に 4 分ずつ、間に 60 秒休み。
# 取りこぼし (dropped_iterations) が送るべき回数の 1% を超えた段で止める。
# 2026-12-02 run_mix.sh (run80.sh から): 800 回/s 一定で配合だけ変える (ユーザ指示「配合の割合を変えてみて、800周が耐えうるか試してみてくれない」)。全配合を回し、途中で止めない。
# 以下は run80.sh の説明: マシンの 8 割を上限とした限界 (ユーザ指示「このマシンのcpu,メモリの8割を上限とした限界を知りたい」)。
#   段の最後 2 分のノード CPU (16 コア比) かメモリが 80% を超えるか、取りこぼし > 1% で停止。
# 出力: steps.csv (段ごとの k6 の要約と時刻)、k6-<rate>.log
cd "$(dirname "$0")"
RATE=${RATE:-800}
# 配合 = ホーム:ユーザー:投稿 (%)。軽い順ではなく、投稿が DB に溜まる影響を後ろへ寄せた順
MIXES=${MIXES:-"60:30:10 100:0:0 0:100:0 45:45:10 50:25:25 30:20:50 0:0:100"}
(kubectl port-forward -n monitoring svc/prometheus-grafana-kube-pr-prometheus 9091:9090 > pf-prom.log 2>&1 &); sleep 4
echo "mix,rate,start,end,reqs,reqs_per_s,dropped,dropped_pct,failed_pct,p50_ms,p90_ms,p95_ms,node_cpu_cores,node_cpu_pct,node_mem_pct,top_container,top_cpu_m,top_throttle_pct" > steps.csv
kubectl create configmap k6-cap -n sn-test --from-file=mixed.js --dry-run=client -o yaml | kubectl apply -f - >/dev/null
for M in $MIXES; do
  R=$RATE; IFS=: read H U C <<< "$M"; PH=$(python3 -c "print($H/100)"); PU=$(python3 -c "print($U/100)")
  kubectl delete job k6cap -n sn-test --ignore-not-found --wait=true >/dev/null
  t0=$(date -Is)
  sed -e "s/__RATE__/$R/" -e "s/__PH__/$PH/" -e "s/__PU__/$PU/" k6-job.tmpl.yaml | kubectl apply -n sn-test -f - >/dev/null
  until [ -n "$(kubectl get job k6cap -n sn-test -o jsonpath='{.status.succeeded}{.status.failed}' 2>/dev/null)" ]; do sleep 10; done
  t1=$(date -Is)
  kubectl logs -n sn-test job/k6cap > k6-$H-$U-$C.log 2>&1
  { printf "%s," "$M"; python3 - "$R" "$t0" "$t1" k6-$H-$U-$C.log; } >> steps.csv <<'P'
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
