#!/bin/bash
# state-smoke (2026-12-03、ユーザ指示「同じ配合を、投稿 2 万件と 11 万件の状態で 1 回ずつ回し、CPU の差を見ます…これで一回試してほしい」)。
# アヌビス審査 A1 (読みの CPU が DB にたまった投稿数で変わる) の確かめ。related_work.md §9.33。
# 1 台固定・HPA 無し・CPU limits 12800m・周波数固定。マニフェスト sn-test-state.yaml (hpa-k6d の sn-test-hpa5.yaml + MongoDB 6 個のメモリ 768Mi → 1536Mi)。
# 手順: 投稿だけ (0:0:100) を 400 回/s で流して投稿を STATE_A 件に → 読みだけ (H:U = 2:1、投稿 0) を 400 回/s・4 分で計測
#      → 投稿を STATE_B 件まで足す → 同じ読みを計測。計測は投稿 0 なので、計測中に状態は変わらない。
# CPU は窓 [k6 開始 +75 s, +225 s] の生カウンタ差分 (cpuraw.py)。
# 出力: cpu.csv (状態ごとのコンテナ別 CPU)、states.csv (各段の投稿数・DB メモリ)、k6-*.log
# 前提: setup80.sh で SETUP OK
cd "$(dirname "$0")"
STATE_A=${STATE_A:-20000}; STATE_B=${STATE_B:-110000}; RATE=${RATE:-400}
(kubectl port-forward -n monitoring svc/prometheus-grafana-kube-pr-prometheus 9091:9090 > pf-prom.log 2>&1 &); sleep 4
kubectl create configmap k6-cap -n sn-test --from-file=mixed.js --dry-run=client -o yaml | kubectl apply -f - >/dev/null
echo "state,container,pods,cpu_m,dt_s" > cpu.csv
echo "label,time,posts,home_timeline_redis,post_storage_mongodb,url_shorten_mongodb,user_timeline_mongodb,user_timeline_redis,post_storage_memcached" > states.csv
posts() { kubectl exec -n sn-test deploy/post-storage-mongodb -- mongo --quiet --eval 'print(db.getSiblingDB("post").post.count())' 2>/dev/null | tail -1; }
snap() {  # 投稿数と DB のメモリ [Mi]
  local T=$(kubectl top pod -n sn-test --no-headers 2>/dev/null)
  local m=""; for d in home-timeline-redis post-storage-mongodb url-shorten-mongodb user-timeline-mongodb user-timeline-redis post-storage-memcached; do m="$m,$(echo "$T" | awk -v d="^$d-" '$1 ~ d{gsub("Mi","",$3); print $3}')"; done
  echo "$1,$(date -Is),$(posts)$m" >> states.csv; tail -1 states.csv
}
job() {  # job <label> <PH> <PU> <DUR>
  kubectl delete job k6cap -n sn-test --ignore-not-found --wait=true >/dev/null
  sed -e "s/__RATE__/$RATE/" -e "s/__PH__/$2/" -e "s/__PU__/$3/" -e "s/__DUR__/$4/" k6-job.tmpl.yaml | kubectl apply -n sn-test -f - >/dev/null
  JT0=$(date +%s)
  until [ -n "$(kubectl get job k6cap -n sn-test -o jsonpath='{.status.succeeded}{.status.failed}' 2>/dev/null)" ]; do sleep 5; done
  kubectl logs -n sn-test job/k6cap > k6-$1.log 2>&1
  echo "$1 $(date -Is) $(grep -E 'http_reqs\.|http_req_failed|dropped_iterations' k6-$1.log | tr -s ' ' | tr '\n' ' ')"
}
fill() {  # fill <label> <目標件数>  投稿だけを流して目標件数まで足す (足りなければもう一度)
  for i in 1 2 3; do
    local now=$(posts); local need=$(( $2 - now ))
    [ "$need" -le 0 ] && break
    job "$1-fill$i" 0 0 "$(( need / RATE + 1 ))s"
  done
  sleep 30; snap "$1"
}
measure() {  # 読みだけ H:U = 2:1 を 4 分。窓は k6 開始 +75〜+225 s
  job "$1-read" 0.6667 0.3333 4m
  python3 cpuraw.py "$1" $((JT0 + 75)) $((JT0 + 225)) >> cpu.csv
  snap "$1-after-read"
}
echo "start $(date -Is) no_turbo=$(cat /sys/devices/system/cpu/intel_pstate/no_turbo)"
snap init
fill A "$STATE_A"; sleep 60; measure A
fill B "$STATE_B"; sleep 60; measure B
kubectl delete job k6cap -n sn-test --ignore-not-found >/dev/null
ps -eo pid,args | awk '/[k]ubectl port-forward -n monitoring svc\/prometheus-grafana-kube-pr-prometheus 9091/{print $1}' | xargs -r kill
echo "DONE $(date -Is)"
