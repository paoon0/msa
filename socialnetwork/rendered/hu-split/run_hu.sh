#!/bin/bash
# hu-split (2026-12-06、ユーザ「回してみて」)。飽和状態 (投稿 11 万件、state-smoke2 P3 のまま) で、H だけ・U だけを 1 回ずつ。
# 目的: try4 の「nginx で H は U の 4.6 倍」は投稿 2 万件 (U がほぼ空の応答) で測ったもの。飽和状態で H と U の重さの差を測り直す (タスク 3 の②の判断材料)。
# 条件は state-smoke2 の読み計測と同じ: 400 回/s・5 分、CPU 窓は k6 開始 +135〜+285 s (生カウンタ差分 cpuraw.py)、1 台固定・HPA 無し・周波数固定。
# 比較対象: state-smoke2 P3 (H:U = 2:1、同じ状態・同じ条件、12/03)。立て直しはしない (読みだけなので状態は変わらない)。
cd "$(dirname "$0")"
RATE=${RATE:-400}
(kubectl port-forward -n monitoring svc/prometheus-grafana-kube-pr-prometheus 9091:9090 > pf-prom.log 2>&1 &); sleep 4
kubectl create configmap k6-cap -n sn-test --from-file=mixed.js --dry-run=client -o yaml | kubectl apply -f - >/dev/null
echo "state,container,pods,cpu_m,dt_s" > cpu.csv
echo "label,time,curr_items,bytes_MB,limit_MB,get_hits,get_misses,evictions" > memstats.csv
posts() { kubectl exec -n sn-test deploy/post-storage-mongodb -- mongo --quiet --eval 'print(db.getSiblingDB("post").post.count())' 2>/dev/null | tail -1; }
job() {  # job <label> <PH> <PU> <DUR>
  kubectl delete job k6cap -n sn-test --ignore-not-found --wait=true >/dev/null
  sed -e "s/__RATE__/$RATE/" -e "s/__PH__/$2/" -e "s/__PU__/$3/" -e "s/__DUR__/$4/" k6-job.tmpl.yaml | kubectl apply -n sn-test -f - >/dev/null
  JT0=$(date +%s)
  until [ -n "$(kubectl get job k6cap -n sn-test -o jsonpath='{.status.succeeded}{.status.failed}' 2>/dev/null)" ]; do sleep 5; done
  kubectl logs -n sn-test job/k6cap > k6-$1.log 2>&1
  echo "$1 $(date -Is) $(grep -E 'http_reqs\.|http_req_failed|dropped_iterations|data_received' k6-$1.log | tr -s ' ' | tr '\n' ' ')"
}
mstat() {
  (kubectl port-forward -n sn-test deploy/post-storage-memcached 11211:11211 > pf-mc.log 2>&1 &); sleep 3
  python3 memstats.py "$1" >> memstats.csv
  ps -eo pid,args | awk '/[k]ubectl port-forward -n sn-test deploy\/post-storage-memcached/{print $1}' | xargs -r kill
}
measure() {  # measure <label> <PH> <PU>
  mstat "$1-before"; job "$1" "$2" "$3" 5m
  python3 cpuraw.py "$1" $((JT0 + 135)) $((JT0 + 285)) >> cpu.csv
  mstat "$1-after"; echo "$1 posts=$(posts)"
}
echo "start $(date -Is) no_turbo=$(cat /sys/devices/system/cpu/intel_pstate/no_turbo) posts=$(posts)"
measure H 1 0; sleep 60
measure U 0 1
kubectl delete job k6cap -n sn-test --ignore-not-found >/dev/null
ps -eo pid,args | awk '/[k]ubectl port-forward -n monitoring svc\/prometheus-grafana-kube-pr-prometheus 9091/{print $1}' | xargs -r kill
echo "DONE $(date -Is)"
