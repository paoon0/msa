#!/bin/bash
# two-smoke でも使う (warm-smoke から写した)。warm-smoke でも使う (state-smoke3 から写した)。state-smoke3 でも使う (state-smoke2 から写した)。state-smoke2 の準備 (state-smoke から写した): SN を ${MANIFEST:-sn-test-cap.yaml} で立て直し (HPA 無し = 全部 1 台)、全グラフを投入し、件数を MongoDB で確かめる。
# 件数が 962 / 37,624 でなければ exit 1 (本番に進まない)。
set -u
cd "$(dirname "$0")"
# 古い port-forward (sn-test 宛て) を PID で止める (pkill -f は自分のシェルに当たるので使わない)
ps -eo pid,args | awk '/[k]ubectl port-forward -n sn-test/{print $1}' | xargs -r kill
echo "delete ns $(date -Is)"; kubectl delete namespace sn-test --wait=true >/dev/null
kubectl create namespace sn-test >/dev/null && kubectl apply -n sn-test -f ${MANIFEST:-sn-test-cap.yaml} >/dev/null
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
kubectl get hpa -n sn-test --no-headers 2>&1 | head -2
echo "SETUP OK $(date -Is)"
