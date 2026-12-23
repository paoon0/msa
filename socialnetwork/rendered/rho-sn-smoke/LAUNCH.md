# rho-sn-smoke: 本番スクリプト run_rho.sh の長めのスモーク (2026-12-08)

- 経緯: ユーザ「12は念のため入れてほしい。その上で長めのスモークを入れて。」
- 中身: 本番と同じ設定で 1 サイクル分 = 2 台の格子 + 1 台の格子 (CYCLE_START=2 なので 2 台が先)。各格子 = 立て直し → 台数合わせ → 15 万件投入 → U400 4 分 → 15 点 × (60+180 s)。見込み約 2.5 時間。
- 確かめること: (1) 新しい rho.js が窓だけの数 (started_win・dropped_win・p50/p95/p99) を出すか、(2) 2 台の台数照合・replicas-check・HPA 0 件、(3) phases.csv・results-times.csv・restarts.csv が埋まるか、status が全部 ok か、(4) 立て直しを 2 回続けても止まらないか、(5) 見張りの誤報が無いか。
- 道具: `../rho-sn/run_rho.sh`・`write_point.py`・`rho.js`・`setup_rho.sh`・`watchdog.sh`、解析手順 `../rho-sn/PREREG.md`。

## 起動
- 2026-12-08T18:54:38+09:00 `nohup bash -c "CYCLE_START=2 CYCLES=1 OUT=/home/mizuki/ダウンロード/DeathStarBench/rendered/rho-sn-smoke bash /home/mizuki/ダウンロード/DeathStarBench/rendered/rho-sn/run_rho.sh" > /home/mizuki/ダウンロード/DeathStarBench/rendered/rho-sn-smoke/nohup.log 2>&1 &` (RUN_RHO START 18:54:38)。見張り `bash /home/mizuki/ダウンロード/DeathStarBench/rendered/rho-sn/watchdog.sh /home/mizuki/ダウンロード/DeathStarBench/rendered/rho-sn-smoke` (背景)。
- 2026-12-08T19:09:54+09:00 ユーザ「一度スモークを止めて、promqを作ってやり直してほしい」で停止 (run_rho.sh を kill、k6 Job 削除)。1 点目 U200C50 の途中。この回の出力は rho-sn-smoke/ に残す (やり直しは rho-sn-smoke2/)。
