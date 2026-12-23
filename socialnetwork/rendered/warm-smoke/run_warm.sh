#!/bin/bash
# warm-smoke (2026-12-07、ユーザ「長めにスモークをして、慣らし等の時間設計をもう少し考えてみてほしい」)。
# SN の ρ 本番 (U と C の 2 軸・15 点・格子ごとに立て直し + 投稿 15 万件) の時間設計を決めるための試験。1 台固定・HPA 無し・周波数固定。
# マニフェスト sn-test-state3-nosave.yaml (state3 = DB メモリ枠 2 倍・memcached -m 1024 + redis 書き出し停止)。
# 見たいこと:
#   (1) 投稿 15 万件を入れた直後 (memcached はほぼ空) に読みを流すと、何分で CPU と memcached の当たり率が落ち着くか → 格子の最初の慣らしの長さ
#   (2) 点を切り替えてから何秒で CPU が落ち着くか (前の点の影響が残るか) → 各点の慣らし (WARM) の長さ
#   (3) いちばん重い点 U800+C100 を 1 台で取りこぼしなく回せるか
# 手順: 投稿 15 万件 → P0 = U だけ 400 回/s を 10 分 (冷えた状態から) → 6 点を各 6 分、休みなしで続ける → 負荷なしで 5 分。
#   6 点は差が大きくなる順: U800C100 → C25 → U200C50 → C100 → U800 → U400C25。
# 記録: steps.csv (各 k6 の開始・終了の UNIX 時刻)、memseries.csv (memcached の stats を 15 秒ごと)、posts.csv (投稿数を 60 秒ごと)、
#   cpu-raw.csv (全コンテナの CPU 累計カウンタの生サンプル、最後に Prometheus から一括取得)、k6-*.log、states.csv。
# 前提: MANIFEST=sn-test-state3-nosave.yaml bash setup80.sh で SETUP OK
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
T_START=$(date +%s)
echo "start $(date -Is) no_turbo=$(cat /sys/devices/system/cpu/intel_pstate/no_turbo)"
snap init
for i in 1 2 3; do need=$(( TARGET - $(posts) )); [ "$need" -le 0 ] && break; job fill$i $FILL_RATE 0 "$(( need / FILL_RATE + 1 ))s"; done
snap filled
# 見張り役の記録係を裏で回す (memcached 15 秒ごと・投稿数 60 秒ごと)。DONE で止まる
(kubectl port-forward -n sn-test deploy/post-storage-memcached 11211:11211 > pf-mc.log 2>&1 &); sleep 3
( while [ ! -f done.flag ]; do python3 memstats.py "$(date +%s)" >> memseries.csv 2>/dev/null; sleep 15; done ) &
( while [ ! -f done.flag ]; do echo "$(date +%s),$(posts)" >> posts.csv; sleep 60; done ) &
job P0-U400cold 400 1 10m
job U800C100 900 0.888889 6m
job C25 25 0 6m
job U200C50 250 0.8 6m
job C100 100 0 6m
job U800 800 1 6m
job U400C25 425 0.941176 6m
kubectl delete job k6cap -n sn-test --ignore-not-found >/dev/null
echo "idle,$(date +%s),$(( $(date +%s) + 300 )),0,0,5m" >> steps.csv; sleep 300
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
