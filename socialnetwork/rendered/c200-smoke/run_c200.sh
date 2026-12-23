#!/bin/bash
# c200-smoke (2026-12-08、ユーザ「7は(i)で実験上問題がなく行えるならしたい。その上で問題が起きないかを確認してほしい」)。
# (i) = 投稿の軸を C 0/50/100/200 に広げる案。1 格子で投稿が 4×(50+100+200)×240 s = 33.6 万件増え、15 万 → 約 48.6 万件になる。確かめること:
#   (1) 最も重い点 U800C200 (計 1000 回/s) を 1 台で失敗・取りこぼし 0 で回せるか
#   (2) 投稿 15 万件と約 49 万件で、スケール対象サービスの CPU が変わらないか (state-smoke3 は 32 万件までしか見ていない)
#   (3) DB のメモリ・memcached の追い出し
# 併せて、本番用に作った新しい道具の試運転: rho.js (U と C を別シナリオ・name タグ・種類別の要約)、setup_rho.sh (索引と redis の確認)、
#   cpu_window.py (OB と同じ形: k6 の開始 +70〜+230 s = 計測 180 s の両端 10 s 内側、窓の内側のサンプルで CPU)。
# 手順: 投稿 15 万件 → 慣らし U400 を 4 分 → S15 の 4 点 → 投稿を 49 万件まで → 慣らし U400 を 4 分 → S49 の 4 点。
#   4 点 (各 4 分 = 慣らし 60 s + 計測 180 s): U400 → U400C100 → C200 → U800C200。1 台固定・HPA 無し・周波数固定。
# 前提: MANIFEST=sn-test-state3-nosave.yaml bash setup_rho.sh で SETUP OK
cd "$(dirname "$0")"
FILL_RATE=400; S1=150000; S2=490000
(kubectl port-forward -n monitoring svc/prometheus-grafana-kube-pr-prometheus 9091:9090 > pf-prom.log 2>&1 &); sleep 4
kubectl create configmap k6-rho -n sn-test --from-file=rho.js --dry-run=client -o yaml | kubectl apply -f - >/dev/null
printf '\xef\xbb\xbf' > points.csv; echo "point,k6_start_ms,win_a,win_b,posts_before,posts_after,rate_u,rate_c,u_reqs,u_failed_rate,u_dropped,u_p95_ms,c_reqs,c_failed_rate,c_dropped,c_p95_ms" >> points.csv
printf '\xef\xbb\xbf' > states.csv; echo "label,time,posts,home_timeline_redis,post_storage_mongodb,url_shorten_mongodb,user_timeline_mongodb,user_timeline_redis,post_storage_memcached" >> states.csv
printf '\xef\xbb\xbf' > memstats.csv; echo "label,time,curr_items,bytes_MB,limit_MB,get_hits,get_misses,evictions" >> memstats.csv
echo "label" > steps.csv
posts() { kubectl exec -n sn-test deploy/post-storage-mongodb -- mongo --quiet --eval 'print(db.getSiblingDB("post").post.count())' 2>/dev/null | tail -1; }
snap() {
  local T=$(kubectl top pod -n sn-test --no-headers 2>/dev/null)
  local m=""; for d in home-timeline-redis post-storage-mongodb url-shorten-mongodb user-timeline-mongodb user-timeline-redis post-storage-memcached; do m="$m,$(echo "$T" | awk -v d="^$d-" '$1 ~ d{gsub("Mi","",$3); print $3}')"; done
  echo "$1,$(date -Is),$(posts)$m" >> states.csv; tail -1 states.csv
}
mstat() {
  (kubectl port-forward -n sn-test deploy/post-storage-memcached 11211:11211 > pf-mc.log 2>&1 &); sleep 3
  python3 memstats.py "$1" >> memstats.csv
  ps -eo pid,args | awk '/[k]ubectl port-forward -n sn-test deploy\/post-storage-memcached/{print $1}' | xargs -r kill
}
job() {  # job <label> <U> <C> <DUR>  → K6S (k6 の開始 ms) と SUM (要約 JSON) を設定
  kubectl delete job k6rho -n sn-test --ignore-not-found --wait=true >/dev/null
  sed -e "s/__U__/$2/" -e "s/__C__/$3/" -e "s/__DUR__/$4/" k6-job.tmpl.yaml | kubectl apply -n sn-test -f - >/dev/null
  until [ -n "$(kubectl get job k6rho -n sn-test -o jsonpath='{.status.succeeded}{.status.failed}' 2>/dev/null)" ]; do sleep 5; done
  kubectl logs -n sn-test job/k6rho > k6-$1.log 2>&1
  K6S=$(grep -o '@@@K6_START@@@ [0-9]*' k6-$1.log | head -1 | awk '{print $2}')
  SUM=$(grep -o '@@@K6_SUMMARY@@@ .*' k6-$1.log | head -1 | cut -d' ' -f2-)
  echo "$1" >> steps.csv
  echo "$1 $(date -Is) start_ms=$K6S $SUM"
}
fill() { for i in 1 2 3; do local need=$(( $2 - $(posts) )); [ "$need" -le 0 ] && break; job "$1-fill$i" 0 $FILL_RATE "$(( need / FILL_RATE + 1 ))s"; done; snap "$1"
  [ "$(posts)" -ge $(( $2 * 95 / 100 )) ] || { echo "!! 投稿が $2 件に届かないので止める"; echo "DONE (中止) $(date -Is)"; exit 1; }; }
measure() {  # measure <label> <U> <C>
  local pb=$(posts); mstat "$1-before"
  job "$1" "$2" "$3" 4m
  [ -z "$K6S" ] && { echo "!! $1: k6 の開始時刻が取れない"; return; }
  local a=$(( K6S / 1000 + 70 )) b=$(( K6S / 1000 + 230 ))   # OB の measure-mix-cpu.sh と同じ形: 慣らし 60 s の後、計測 180 s の両端 10 s ずつ内側 (160 s)
  python3 cpu_window.py "$1" $a $b cpu.csv cpu-raw.csv || echo "!! $1: CPU 取得失敗"
  local pa=$(posts); mstat "$1-after"
  python3 - "$1" "$K6S" $a $b $pb $pa "$2" "$3" "$SUM" >> points.csv <<'PY'
import sys, json
pt, k6s, a, b, pb, pa, ru, rc, js = sys.argv[1:]
d = json.loads(js); f = lambda s, k: '' if s not in d else d[s].get(k, '')
print(','.join(map(str, [pt, k6s, a, b, pb, pa, ru, rc] + [f('uread', k) for k in ('reqs', 'failed_rate', 'dropped', 'p95_ms')] + [f('compose', k) for k in ('reqs', 'failed_rate', 'dropped', 'p95_ms')])))
PY
}
points() { measure "$1-U400" 400 0; measure "$1-U400C100" 400 100; measure "$1-C200" 0 200; measure "$1-U800C200" 800 200; }
echo "start $(date -Is) no_turbo=$(cat /sys/devices/system/cpu/intel_pstate/no_turbo)"
snap init
fill S15 $S1; job warm1 400 0 4m; points S15; snap S15-end
fill S49 $S2; job warm2 400 0 4m; points S49; snap S49-end
kubectl delete job k6rho -n sn-test --ignore-not-found >/dev/null
ps -eo pid,args | awk '/[k]ubectl port-forward -n monitoring svc\/prometheus-grafana-kube-pr-prometheus 9091/{print $1}' | xargs -r kill
echo "DONE $(date -Is)"
