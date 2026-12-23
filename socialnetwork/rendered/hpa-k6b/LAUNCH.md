# SN HPA 確認 3 回目: 案 B (k6 で毎回接続を張り直す) (2026-11-16, ユーザ指示「Bでいい」)
- kubectl create configmap k6-mixed -n sn-test --from-file=mixed.js   (公式 mixed-workload.lua を k6 に書き写し + noConnectionReuse: true)
- nohup ./watch.sh ./hpa-timeline.csv 1080 &   (15 秒ごとの HPA 記録)
- 2026-11-16 17:16:02 kubectl apply -n sn-test -f k6-job.yaml  → 実行
条件: 300 回/s 一定 10 分 (前回 wrk2 -R 300 -d 600 と同じ)、HPA は ../sn-hpa-cpu60.yaml の 12 個を継続 (開始時全て 1 台)
- 結果 (2026-11-16 17:40 記入): k6 17:16–17:26:32、記録係〜17:34:17。到達 57.1 回/s (目標 300)、35,610 回、失敗 269 (0.75%)、取りこぼし 144,391、遅延 中央値 0.53 s / p90 24 s / 最大 60 s (k6 の既定タイムアウト)。HPA: nginx-thrift 1→2 (17:16:59)→4 (17:20:01)→5 (17:23:49、上限)→1 (17:32:09)、post-storage-service 1→2 (17:23:49)→1。他は 1 台。Pod 別 CPU (17:24–17:26 平均): nginx 5 台 = 100/84/71/65/55m (全台に仕事が回った、最大÷平均 1.33)、絞られた割合 100/95/61/53/36%。nginx 合計約 375m ÷ 57 回/s ≈ 6.6 ms/回 (前回 wrk2 は 100m ÷ 38.6 ≈ 2.6 ms/回、推定・条件が違うので参考)。
