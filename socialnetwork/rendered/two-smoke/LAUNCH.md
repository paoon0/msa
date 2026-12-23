# 2 台の格子のスモーク (two-smoke、2026-12-08)
ユーザ「1はやってよい」 (アヌビス審査 2026-12-07 の必須 1「2 台の格子のスモークを最低 1 回」、`../warm-smoke/LAUNCH.md`・`km2/approach/related_work.md` §9.33)。

## 設定
- マニフェスト `sn-test-state3-nosave.yaml` (warm-smoke と同じ)。立て直し後にスケール対象 13 サービスを `kubectl scale --replicas=2` (DB は 1 台)。HPA 無し・limits 12800m・周波数固定。k6 は warm-smoke と同じ (CLOSE_EVERY=20、1 回ごとにくじで U / 投稿)。
- 手順 `run_two.sh`: 投稿 15 万件 → 慣らし U だけ 400 回/s・4 分 → U800C100 → C25 → U400C50 (各 6 分、休みなし) → 負荷なし 3 分。
- 見るもの: 2 つの Pod の CPU の偏り、角の点の失敗・取りこぼし、ノードの使用コア、k6 の CPU。warm-smoke (1 台) と同じ点で比べる。
- 見張り `watchdog.sh` (warm-smoke の写し)。

## 起動
- 2026-12-08T00:16:01+09:00 の直前に `nohup bash -c "MANIFEST=sn-test-state3-nosave.yaml bash $D/setup80.sh > $D/setup.log 2>&1 && bash $D/run_two.sh > $D/run.log 2>&1" &` (D = /home/mizuki/ダウンロード/DeathStarBench/rendered/two-smoke) と見張り `bash /home/mizuki/ダウンロード/DeathStarBench/rendered/two-smoke/watchdog.sh` (背景)。
- 00:17:57 13 サービスを 2/2 に。00:50:18 DONE。見張りは異常なし (再起動 0、温度 44〜58℃)。全点で失敗 0・取りこぼし 0 (dropped の行なし)。投稿 150,401 → 213,397。

## 結果 (`pod_balance.py` → `pod-balance.csv`、窓 = 各点の開始 +90〜+345 s、比 = 大きい Pod ÷ 小さい Pod)
- **2 台でも全点で失敗 0・取りこぼし 0**。角の点 U800C100 も p95 10.2 ms。
- **nginx は 2 つの Pod にほぼ均等** (比 1.01〜1.05)。k6 の CLOSE_EVERY=20 の張り直しで振り分けられている。
- 奥のサービスは少し偏る: post-storage 1.19 (U800C100)・1.51 (U400C50)、user-timeline 1.17〜1.18、compose-post 1.10 (U800C100)・2.05 (C25、計 50 m の軽い点)。どの点でも両方の Pod が働いている (「片方が遊んでいる」ことはない)。C++ サービス間の接続の使い回し (keepalive 10 s) によると見ているが未確認。
- 2 台の合計 vs 1 台 (warm-smoke の同じ点): U800C100 で 6160 vs 6079 m (+1.3%)、C25 で 164 vs 159 m (+3.1%)。サービス別では compose-post +5.3%、user-timeline +3.1%、nginx +0.9%。
- ρ は 2 台の合計で出すので、偏り自体は ρ を壊さない。ただし「2 台 = 2 倍の能力」ではなく、post-storage は片方が 1.2〜1.5 倍働いている。限界として記録。
- 限界: 各 1 回、3 点のみ、1 台側は別の日 (warm-smoke) の別の順番で測った値。
