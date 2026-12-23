#!/bin/bash
# SN の ρ 計測用の準備 (2026-12-08、warm-smoke の setup80.sh を写して足した)。SN を ${MANIFEST:-sn-test-state3-nosave.yaml} で立て直し (全部 1 台・HPA 無し)、
# 全グラフを投入し、件数を MongoDB で確かめる。件数が 962 / 37,624 でなければ exit 1。
# 足したもの (ユーザ「5 出来るならしてほしい」= アヌビス必須 5):
#   * mongo の索引 (インデックス) の確認。SN の 5 つのサービスは起動時に mongo へ索引を作らせるが、mongo より先に起動すると
#     「Failed to create mongodb index, try again」で再試行する (warm-smoke で 6 行確認)。作られないまま測ると検索が全件走査になるので、
#     5 つ (url-shorten.shortened_url / post.post_id / user.user_id / user-timeline.user_id / social-graph.user_id) が揃っていなければ exit 1。
#     索引の名前と一覧は socialNetwork/src/*/…Service.cpp の CreateIndex 呼び出しから。
#   * 3 つの redis の save が空 (書き出し停止) であること。空でなければ exit 1。
set -u
cd "$(dirname "$0")"
# 古い port-forward (sn-test 宛て) を PID で止める (pkill -f は自分のシェルに当たるので使わない)
ps -eo pid,args | awk '/[k]ubectl port-forward -n sn-test/{print $1}' | xargs -r kill
echo "delete ns $(date -Is)"; kubectl delete namespace sn-test --wait=true >/dev/null
kubectl create namespace sn-test >/dev/null && kubectl apply -n sn-test -f ${MANIFEST:-sn-test-state3-nosave.yaml} >/dev/null
echo "applied $(date -Is)"; sleep 20
kubectl wait --for=condition=Ready pod --all -n sn-test --timeout=1200s >/dev/null
echo "ready $(date -Is) pods=$(kubectl get pods -n sn-test --no-headers | grep -c '1/1 *Running')"
(kubectl port-forward -n sn-test svc/nginx-thrift 8080:8080 > pf.log 2>&1 &); sleep 5
curl -s -o /dev/null -w "curl %{http_code}\n" -m 5 http://localhost:8080/
python3 ../sn_init_graph.py ~/ダウンロード/DeathStarBench/socialNetwork http://localhost:8080 socfb-Reed98 > init-graph.log 2>&1
echo "graph $(date -Is) $(tr '\n' ' ' < init-graph.log)"
ps -eo pid,args | awk '/[k]ubectl port-forward -n sn-test/{print $1}' | xargs -r kill
U=$(kubectl exec -n sn-test deploy/user-mongodb -- mongo --quiet --eval 'print(db.getSiblingDB("user").user.count())')
F=$(kubectl exec -n sn-test deploy/social-graph-mongodb -- mongo --quiet --eval 'var r=db.getSiblingDB("social-graph").getCollection("social-graph").aggregate([{$group:{_id:null,f:{$sum:{$size:{$ifNull:["$followers",[]]}}}}}]).toArray()[0]; print(r.f)')
echo "count users=$U followers=$F"
[ "$U" = 962 ] && [ "$F" = 37624 ] || { echo "件数が合わないので止める"; exit 1; }
ixok=1
for spec in url-shorten:url-shorten:shortened_url post-storage:post:post_id user:user:user_id user-timeline:user-timeline:user_id social-graph:social-graph:user_id; do
  IFS=: read dep db key <<< "$spec"
  has=$(kubectl exec -n sn-test deploy/$dep-mongodb -- mongo --quiet --eval "print(db.getSiblingDB('$db').getCollection('$db').getIndexes().some(function(i){return i.key['$key']===1}))" 2>/dev/null | tail -1)
  echo "index $db.$key = $has"; [ "$has" = true ] || ixok=0
done
[ "$ixok" = 1 ] || { echo "索引が無いので止める"; exit 1; }
for r in home-timeline-redis social-graph-redis user-timeline-redis; do
  sv=$(kubectl exec -n sn-test deploy/$r -- redis-cli CONFIG GET save 2>/dev/null | sed -n 2p)
  echo "redis $r save=[$sv]"; [ -z "$sv" ] || { echo "redis の書き出しが止まっていないので止める"; exit 1; }
done
kubectl get hpa -n sn-test --no-headers 2>&1 | head -2
echo "SETUP OK $(date -Is)"
