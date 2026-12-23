# SN HPA 機能確認 (2026-11-14, ユーザ指示「Hpaを機能させられるか実験してほしい」)
- kubectl apply -n sn-test -f ../sn-hpa-cpu60.yaml   (HPA 12 個, CPU 60%, 1-5 台)
- kubectl create configmap k6-read -n sn-test --from-file=read.js
- nohup ./watch.sh ./hpa-timeline.csv 1100 &         (15 秒ごとの HPA 記録)
- kubectl apply -n sn-test -f k6-job.yaml            起動 2026-11-14 21:34:43  → 結果: 実行
負荷: 読み取りのみ (home/user-timeline 半々)、30/s 2分 → 300/s へ 4分で上げる → 300/s 4分 → 停止後 7 分スケールイン観察
- 結果 (2026-11-15 記入): k6 は Complete (21:35–21:45)。記録係は 21:52:53 まで。HPA 12 個は 1 台→ nginx-thrift 2 台・user-timeline-service 2 台、21:50:51 に両方 1 台へ戻った。到達 105 回/s・取りこぼし 51,936・失敗 1 件・中央値 1.52 s。nginx 2 台目は CPU 0m (keep-alive 接続固定)。詳しくは msa/km2/approach/related_work.md §9.25。HPA 12 個と ConfigMap k6-read、Job k6read はクラスタに残してある。
