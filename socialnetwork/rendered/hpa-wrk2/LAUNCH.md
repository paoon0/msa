- 2026-11-15 17:40:01 kubectl apply -n sn-test -f wrk2-pod.yaml (作業用 Pod) → 実行
- (Pod 内) apt で build-essential libssl-dev zlib1g-dev git luarocks、luarocks install luasocket、DSB 6ecb097 の wrk2 + LuaJIT 2090842 (submodule) を取得して make
- nohup ./watch.sh ./hpa-timeline.csv 1080 &   (15 秒ごとの HPA 記録)
- kubectl exec -n sn-test wrk2 -- bash -c 'cd /root/dsb && (nohup ./wrk2/wrk -D exp -t 4 -c 100 -d 600 -L -s ./socialNetwork/wrk2/scripts/social-network/mixed-workload.lua http://nginx-thrift:8080/wrk2-api/home-timeline/read -R 300 > /root/wrk.out 2>&1; touch /root/done) &'
  wrk 開始 (Pod 内 UTC): Sun Nov 15 08:44:11 2026 → 実行。exec が戻らず Bash が背景に回った (wrk は動作)
  HPA は ../sn-hpa-cpu60.yaml の 12 個を前回から継続。フォロワー 0 のユーザ 35/962
- (Pod 内) apt で build-essential libssl-dev zlib1g-dev git luarocks、luarocks install luasocket、DSB 6ecb097 の wrk2 + LuaJIT 2090842 を取得して make
- nohup ./watch.sh ./hpa-timeline.csv 1080 &   (15 秒ごとの HPA 記録)
- 2026-11-15 17:54:12 kubectl exec -n sn-test wrk2 -- ./wrk2/wrk -D exp -t 4 -c 100 -d 600 -L -s ./socialNetwork/wrk2/scripts/social-network/mixed-workload.lua http://nginx-thrift:8080/wrk2-api/home-timeline/read -R 300  → 実行
  (HPA は ../sn-hpa-cpu60.yaml の 12 個を前回から継続。フォロワー 0 のユーザ 35/962)
- 結果 (2026-11-15 18:05 記入): wrk 17:44:11–17:54:16、記録係〜18:02:31。到達 38.63 回/s (目標 300)、23,184 回、Non-2xx 109 (0.47%)、read エラー 187・timeout 68、遅延 p50 2.21 分 / p99 8.64 分 (wrk2 は予定時刻から測るので積み残しが遅延に入る)。HPA: nginx-thrift のみ 1→2 (17:45:11)→1 (17:59:51)、他 11 個は 1 台のまま (最大 45%)。Pod 別 CPU: 17:45–17:51 は旧 Pod x4pkk が 100m・新 Pod tzbq9 が 0m、17:52 以降は逆転 (新 100m・旧 0m) = 常に片方だけ、平均 50% で 3 台目へ進まず。逆転の原因は未確認 (旧 Pod はスケールインで削除済みでログ取れず)。wrk.out あり。
