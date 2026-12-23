#!/bin/bash
# state-smoke3 (2026-12-07、ユーザ「そもそも32万件近い状態と、11万件の時とで、負荷のかかり方に違いがないかを見た方が良いと思う」「試験は初めて良い」)。
# SN の ρ (U と C の 2 軸、格子 15 点、台数ごとに立て直す) では 1 台ぶんで 15 万 → 約 32 万件までたまる。その両端で負荷のかかり方が同じかを見る。
# マニフェスト sn-test-state3.yaml (DB のメモリ枠 2 倍、post-storage-memcached -m 1024)。1 台固定・HPA 無し・limits 12800m・周波数固定。
# 手順: 15 万件まで投稿 → S15 の 3 点 → 32 万件まで投稿 → S32 の 3 点。
#   3 点 (各 5 分、CPU 窓は k6 開始 +135〜+285 s の生カウンタ差分): U だけ 400 回/s → U 400 + 投稿 50 (計 450 回/s) → 投稿だけ 100 回/s。
#   計測の点でも投稿は足される (S15 側で 15 万 → 約 19.5 万、S32 側で 32 万 → 約 36.5 万)。各点の前後で投稿数と memcached の stats を記録。
# 前提: MANIFEST=sn-test-state3.yaml bash setup80.sh で SETUP OK
cd "$(dirname "$0")"
S1=${S1:-150000}; S2=${S2:-320000}; FILL_RATE=${FILL_RATE:-400}
(kubectl port-forward -n monitoring svc/prometheus-grafana-kube-pr-prometheus 9091:9090 > pf-prom.log 2>&1 &); sleep 4
kubectl create configmap k6-cap -n sn-test --from-file=mixed.js --dry-run=client -o yaml | kubectl apply -f - >/dev/null
echo "state,container,pods,cpu_m,dt_s" > cpu.csv
echo "label,time,posts,home_timeline_redis,post_storage_mongodb,url_shorten_mongodb,user_timeline_mongodb,user_timeline_redis,post_storage_memcached" > states.csv
echo "label,time,curr_items,bytes_MB,limit_MB,get_hits,get_misses,evictions" > memstats.csv
posts() { kubectl exec -n sn-test deploy/post-storage-mongodb -- mongo --quiet --eval 'print(db.getSiblingDB("post").post.count())' 2>/dev/null | tail -1; }
snap() {  # 投稿数と DB のメモリ [Mi]
  local T=$(kubectl top pod -n sn-test --no-headers 2>/dev/null)
  local m=""; for d in home-timeline-redis post-storage-mongodb url-shorten-mongodb user-timeline-mongodb user-timeline-redis post-storage-memcached; do m="$m,$(echo "$T" | awk -v d="^$d-" '$1 ~ d{gsub("Mi","",$3); print $3}')"; done
  echo "$1,$(date -Is),$(posts)$m" >> states.csv; tail -1 states.csv
}
job() {  # job <label> <RATE> <PH> <PU> <DUR>
  kubectl delete job k6cap -n sn-test --ignore-not-found --wait=true >/dev/null
  sed -e "s/__RATE__/$2/" -e "s/__PH__/$3/" -e "s/__PU__/$4/" -e "s/__DUR__/$5/" k6-job.tmpl.yaml | kubectl apply -n sn-test -f - >/dev/null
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
fill() {  # fill <label> <目標件数>
  for i in 1 2 3; do
    local now=$(posts); local need=$(( $2 - now ))
    [ "$need" -le 0 ] && break
    job "$1-fill$i" "$FILL_RATE" 0 0 "$(( need / FILL_RATE + 1 ))s"
  done
  sleep 30; snap "$1"
}
measure() {  # measure <label> <RATE> <PH> <PU>
  mstat "$1-before"; snap "$1-before"
  job "$1" "$2" "$3" "$4" 5m
  python3 cpuraw.py "$1" $((JT0 + 135)) $((JT0 + 285)) >> cpu.csv
  snap "$1-after"; mstat "$1-after"; sleep 60
}
points() {  # points <状態名>
  measure "$1-U400" 400 0 1
  measure "$1-U400C50" 450 0 0.888889
  measure "$1-C100" 100 0 0
}
echo "start $(date -Is) no_turbo=$(cat /sys/devices/system/cpu/intel_pstate/no_turbo)"
snap init
fill S15 "$S1"; sleep 60; points S15
fill S32 "$S2"; sleep 60; points S32
kubectl delete job k6cap -n sn-test --ignore-not-found >/dev/null
ps -eo pid,args | awk '/[k]ubectl port-forward -n monitoring svc\/prometheus-grafana-kube-pr-prometheus 9091/{print $1}' | xargs -r kill
echo "DONE $(date -Is)"
