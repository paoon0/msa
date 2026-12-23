#!/bin/bash
# two-smoke (2026-12-08、ユーザ「1はやってよい」= アヌビス審査の必須 1「2 台の格子のスモーク」)。warm-smoke の run_warm.sh を写して 2 台用に変えた。
# 見たいこと: スケール対象 13 サービスを全部 2 台にしたとき (DB は 1 台)、(1) 2 つの Pod に負荷が偏らないか (Pod 別 CPU の比)、
#   (2) 角の点 U800C100 で失敗・取りこぼし 0 か、(3) ノードの使用コアと k6 の CPU。1 台の warm-smoke と同じ点を並べて比べる。
# 手順: 立て直し (setup80.sh、全部 1 台) → 13 サービスを 2 台に → 投稿 15 万件 → 慣らし = U だけ 400 回/s を 4 分
#   → U800C100・C25・U400C50 を各 6 分・休みなし → 負荷なし 3 分。マニフェスト sn-test-state3-nosave.yaml。周波数固定。
# 記録: steps.csv、memseries.csv、posts.csv、states.csv、cpu-raw.csv (Pod 別の CPU 累計の生サンプル)、k6-*.log、replicas.txt
cd "$(dirname "$0")"
FILL_RATE=400; TARGET=150000
(kubectl port-forward -n monitoring svc/prometheus-grafana-kube-pr-prometheus 9091:9090 > pf-prom.log 2>&1 &); sleep 4
kubectl create configmap k6-cap -n sn-test --from-file=mixed.js --dry-run=client -o yaml | kubectl apply -f - >/dev/null
echo "label,start_unix,end_unix,rate,p_user,dur" > steps.csv
echo "label,time,posts,home_timeline_redis,post_storage_mongodb,url_shorten_mongodb,user_timeline_mongodb,user_timeline_redis,post_storage_memcached" > states.csv
echo "label,time,curr_items,bytes_MB,limit_MB,get_hits,get_misses,evictions" > memseries.csv
echo "time_unix,posts" > posts.csv
posts() { kubectl exec -n sn-test deploy/post-storage-mongodb -- mongo --quiet --eval 'print(db.getSiblingDB("post").post.count())' 2>/dev/null | tail -1; }
snap() {
  local T=$(kubectl top pod -n sn-test --no-headers 2>/dev/null)
  local m=""; for d in home-timeline-redis post-storage-mongodb url-shorten-mongodb user-timeline-mongodb user-timeline-redis post-storage-memcached; do m="$m,$(echo "$T" | awk -v d="^$d-" '$1 ~ d{gsub("Mi","",$3); print $3}')"; done
  echo "$1,$(date -Is),$(posts)$m" >> states.csv; tail -1 states.csv
}
job() {  # job <label> <RATE> <PU> <DUR>  (H は使わないので P_HOME=0、残りが投稿)
  kubectl delete job k6cap -n sn-test --ignore-not-found --wait=true >/dev/null
  sed -e "s/__RATE__/$2/" -e "s/__PH__/0/" -e "s/__PU__/$3/" -e "s/__DUR__/$4/" k6-job.tmpl.yaml | kubectl apply -n sn-test -f - >/dev/null
  local t0=$(date +%s)
  until [ -n "$(kubectl get job k6cap -n sn-test -o jsonpath='{.status.succeeded}{.status.failed}' 2>/dev/null)" ]; do sleep 5; done
  kubectl logs -n sn-test job/k6cap > k6-$1.log 2>&1
  echo "$1,$t0,$(date +%s),$2,$3,$4" >> steps.csv
  echo "$1 $(date -Is) $(grep -E 'http_reqs\.|http_req_failed|dropped_iterations|http_req_duration\.' k6-$1.log | tr -s ' ' | tr '\n' ' ')"
}
SCAL="nginx-thrift compose-post-service post-storage-service user-timeline-service home-timeline-service social-graph-service text-service unique-id-service url-shorten-service user-mention-service user-service media-service media-frontend"
for d in $SCAL; do kubectl scale deploy/$d -n sn-test --replicas=2 >/dev/null; done
for d in $SCAL; do kubectl rollout status deploy/$d -n sn-test --timeout=300s >/dev/null; done
kubectl get deploy -n sn-test --no-headers | awk '{print $1, $2}' > replicas.txt; echo "scaled $(date -Is) $(awk '$2=="2/2"' replicas.txt | wc -l) deployments at 2/2"
T_START=$(date +%s)
echo "start $(date -Is) no_turbo=$(cat /sys/devices/system/cpu/intel_pstate/no_turbo)"
snap init
for i in 1 2 3; do need=$(( TARGET - $(posts) )); [ "$need" -le 0 ] && break; job fill$i $FILL_RATE 0 "$(( need / FILL_RATE + 1 ))s"; done
snap filled
# 見張り役の記録係を裏で回す (memcached 15 秒ごと・投稿数 60 秒ごと)。DONE で止まる
(kubectl port-forward -n sn-test deploy/post-storage-memcached 11211:11211 > pf-mc.log 2>&1 &); sleep 3
( while [ ! -f done.flag ]; do python3 memstats.py "$(date +%s)" >> memseries.csv 2>/dev/null; sleep 15; done ) &
( while [ ! -f done.flag ]; do echo "$(date +%s),$(posts)" >> posts.csv; sleep 60; done ) &
job P0-U400warm 400 1 4m
job U800C100 900 0.888889 6m
job C25 25 0 6m
job U400C50 450 0.888889 6m
kubectl delete job k6cap -n sn-test --ignore-not-found >/dev/null
echo "idle,$(date +%s),$(( $(date +%s) + 180 )),0,0,3m" >> steps.csv; sleep 180
snap end; touch done.flag; sleep 20
T_END=$(date +%s)
python3 - "$T_START" "$T_END" > cpu-raw.csv <<'PY'
import sys, json, urllib.request, urllib.parse
t0, t1 = int(sys.argv[1]), int(sys.argv[2])
q = 'container_cpu_usage_seconds_total{namespace="sn-test",container!="",container!="POD"}[%ds]' % (t1 - t0 + 60)
u = 'http://localhost:9091/api/v1/query?' + urllib.parse.urlencode({'query': q, 'time': t1})
print('container,pod,ts,cpu_seconds')
for r in json.load(urllib.request.urlopen(u))['data']['result']:
    for ts, v in r['values']:
        print(f"{r['metric']['container']},{r['metric']['pod']},{ts},{v}")
PY
echo "cpu-raw rows $(wc -l < cpu-raw.csv)"
ps -eo pid,args | awk '/[k]ubectl port-forward -n (monitoring svc\/prometheus-grafana-kube-pr-prometheus 9091|sn-test deploy\/post-storage-memcached)/{print $1}' | xargs -r kill
echo "DONE $(date -Is)"
