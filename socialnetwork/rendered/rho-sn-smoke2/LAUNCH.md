# rho-sn-smoke2: 本番スクリプト run_rho.sh の長めのスモーク、やり直し (2026-12-08)

- 経緯: rho-sn-smoke (18:54 起動) をユーザ「一度スモークを止めて、promqを作ってやり直してほしい」で 1 点目の途中で停止 (`../rho-sn-smoke/LAUNCH.md`)。
  Prometheus への問い合わせを、手元からのポート転送から OB と同じ Pod "promq" (curlimages/curl) 経由に変えた。promq は立て直しで消えない namespace sn-tools に置く。
  変更後、c200-smoke の S15-U400 を promq 経由で取り直し、cpu.csv と ±0.1 m で一致を確認。
- 止める前に分かったこと: 新しい rho.js は窓だけの数 (started_win・dropped_win 等) を出していた (投入と温めの要約)。
- 中身: 本番と同じ設定で 1 サイクル分 = 2 台の格子 + 1 台の格子 (CYCLE_START=2 なので 2 台が先)。見込み約 2.5 時間。
- 確かめること: (1) 窓だけの数が計測点でも出るか、(2) 2 台の台数照合・replicas-check・HPA 0 件、(3) phases.csv・results-times.csv・restarts.csv が埋まり status が全部 ok か、(4) 立て直しを 2 回続けても止まらないか、(5) promq 経由の問い合わせが全点で取れるか、(6) 見張りの誤報が無いか。

## 起動
- 2026-12-08T19:10:44+09:00 `nohup bash -c "CYCLE_START=2 CYCLES=1 OUT=/home/mizuki/ダウンロード/DeathStarBench/rendered/rho-sn-smoke2 bash /home/mizuki/ダウンロード/DeathStarBench/rendered/rho-sn/run_rho.sh" > /home/mizuki/ダウンロード/DeathStarBench/rendered/rho-sn-smoke2/nohup.log 2>&1 &` (START 2026-12-08T19:10:38+09:00)。見張り `bash /home/mizuki/ダウンロード/DeathStarBench/rendered/rho-sn/watchdog.sh /home/mizuki/ダウンロード/DeathStarBench/rendered/rho-sn-smoke2` (背景)。
- 2026-12-08T19:31:08+09:00 見張りが 19:30:54 に誤報で終了 (results-times.csv の行末が CRLF で status が "ok\r" と読まれた。実際は ok)。watchdog.sh を直して見張りを再起動。実験はそのまま継続。

## 結果 (2026-12-08 21:53:46 DONE、確認 21:57)
- 30 点 (2 台 15 点 → 立て直し → 1 台 15 点) すべて point_status = ok、row_status 840 行すべて ok。
- 取りこぼし (窓) 全点 0、失敗率 全点 0、絞り 0% (全行)。U の p50 6.8〜7.7 ms、C の p50 5.4〜6.7 ms。
- 再起動 0 回 (restarts.csv)、台数照合 54 行すべて ok・HPA 0。窓の余白は全点 10 s / 10 s。
- 2 回目の立て直し (20:32〜20:34、約 2 分) → 投稿流し込み 約 6.5 分 → 慣らし 4 分、いずれも正常。投稿数は格子ごとに 150,400 前後から始まり 486,410 で終わる。
- 1 サイクルだけの当てはめ (区間なし、参考): 読み (U) で CPU が動くのは nginx-thrift (β≈5.2)・post-storage-service (≈1.2)・user-timeline-service (≈0.5) の 3 つだけ。
  ρ = nginx 0.16/0.18、post-storage 0.37/0.38、user-timeline 0.57/0.60 (1 台/2 台)。残り 10 サービスは β≈0 (読みを通らない) で ρ は定まらない。
- 15 点の CPU 合計: 1 台 59.07 コア·点、2 台 59.63 (+0.9%)。
