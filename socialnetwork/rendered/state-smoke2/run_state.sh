#!/bin/bash
# state-smoke2 (2026-12-03、ユーザ指示「では飽和させてから計測しよう」)。state-smoke の続き: 投稿 11 万件で読みの CPU が飽和しているかの確かめ。
# 変更 (sn-test-state2.yaml): post-storage-memcached のキャッシュ -m 64MB (既定) → 512MB (メモリ枠 1536Mi)、home-timeline-redis 2048 → 3072Mi。
# 手順: 11 万件 → 読み計測 P1 → 20 万件まで足す → 読み計測 P2 → 立て直して 11 万件 → 読み計測 P3 (時間の経過と状態を分ける)。
# 読み計測: 読みだけ H:U = 2:1・400 回/s・5 分 (最初の 2 分はキャッシュを温める)、CPU 窓は k6 開始 +135〜+285 s (150 s、生カウンタ差分)。
# memcached の当たり・外れ・追い出しを計測の前後で memstats.csv に記録。
cd "$(dirname "$0")"
S1=${S1:-110000}; S2=${S2:-200000}; RATE=${RATE:-400}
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
mstat() {  # memcached の stats (port-forward を張って 1 行)
  (kubectl port-forward -n sn-test deploy/post-storage-memcached 11211:11211 > pf-mc.log 2>&1 &); sleep 3
  python3 memstats.py "$1" >> memstats.csv
  ps -eo pid,args | awk '/[k]ubectl port-forward -n sn-test deploy\/post-storage-memcached/{print $1}' | xargs -r kill
}
measure() {  # 読みだけ H:U = 2:1 を 5 分。窓は k6 開始 +135〜+285 s
  mstat "$1-before"
  job "$1-read" 0.6667 0.3333 5m
  python3 cpuraw.py "$1" $((JT0 + 135)) $((JT0 + 285)) >> cpu.csv
  snap "$1-after-read"; mstat "$1-after"
}
echo "label,time,curr_items,bytes_MB,limit_MB,get_hits,get_misses,evictions" > memstats.csv
echo "start $(date -Is) no_turbo=$(cat /sys/devices/system/cpu/intel_pstate/no_turbo)"
snap init
fill P1 "$S1"; sleep 60; measure P1
fill P2 "$S2"; sleep 60; measure P2
# 立て直して 11 万件をもう一度 (setup80.sh は port-forward を全部止めるので Prometheus も張り直す)
echo "rebuild $(date -Is)"
MANIFEST=sn-test-state2.yaml bash setup80.sh > setup-rebuild.log 2>&1 || { echo "DONE 立て直し失敗 $(date -Is)"; exit 1; }
(kubectl port-forward -n monitoring svc/prometheus-grafana-kube-pr-prometheus 9091:9090 > pf-prom.log 2>&1 &); sleep 4
kubectl create configmap k6-cap -n sn-test --from-file=mixed.js --dry-run=client -o yaml | kubectl apply -f - >/dev/null
snap init2
fill P3 "$S1"; sleep 60; measure P3
kubectl delete job k6cap -n sn-test --ignore-not-found >/dev/null
ps -eo pid,args | awk '/[k]ubectl port-forward -n monitoring svc\/prometheus-grafana-kube-pr-prometheus 9091/{print $1}' | xargs -r kill
echo "DONE $(date -Is)"
