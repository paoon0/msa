# 投稿の軸を 0/50/100/200 に広げてよいかの確認 (c200-smoke、2026-12-08)
ユーザ「7は(i)で実験上問題がなく行えるならしたい。その上で問題が起きないかを確認してほしい」 (アヌビス審査 2026-12-07 の必須 7、`km2/approach/related_work.md` §9.33)。
本番用の新しい道具 (`../rho-sn/`) の試運転を兼ねる: rho.js (U と C を別シナリオ・name タグ・種類別要約。ユーザ「2は分けるようにしてほしい」「変更してよい」)、setup_rho.sh (索引と redis の確認。ユーザ「5 出来るならしてほしい」)、cpu_window.py (OB と同じ窓 = k6 開始 +70〜+230 s・窓の内側のサンプル。ユーザ「OBと同じ形で問題がないならOBと同じ形にしてほしい」)。

## 設定
- マニフェスト `sn-test-state3-nosave.yaml`。1 台固定・HPA 無し・limits 12800m・周波数固定。
- 手順 `run_c200.sh`: 投稿 15 万件 → 慣らし U400 4 分 → S15 の 4 点 → 投稿 49 万件まで → 慣らし U400 4 分 → S49 の 4 点。4 点 (各 4 分): U400 → U400C100 → C200 → U800C200。
- 確かめること: (1) U800C200 (1000 回/s) が 1 台で失敗・取りこぼし 0、(2) 15 万件と約 49 万件でスケール対象の CPU が変わらないか、(3) DB メモリ・memcached の追い出し、(4) 新しい道具が正しく記録するか (k6 の時系列警告が消えるか、k6 のメモリ)。
- 投稿数の見込み: 15 万 → S15 で +12 万 (27 万) → 49 万 → S49 で +12 万 (61 万)。

## 起動
- 2026-12-08T00:50:59+09:00 `nohup bash -c "MANIFEST=sn-test-state3-nosave.yaml bash $D/setup_rho.sh > $D/setup.log 2>&1 && bash $D/run_c200.sh > $D/run.log 2>&1" &` (D = /home/mizuki/ダウンロード/DeathStarBench/rendered/c200-smoke) と見張り `bash /home/mizuki/ダウンロード/DeathStarBench/rendered/c200-smoke/watchdog.sh` (背景)。
- 00:52:47 SETUP OK (索引 5 つ true、redis save 3 つとも空)。01:50:38 DONE。見張りは異常なし (再起動 0、温度 ≤58℃、マシンのメモリ ≤40%)。

## 結果 (`points.csv`・`cpu.csv`・`compare_states.py` → `compare-states.csv`、窓 = k6 開始 +70〜+230 s)
- **新しい道具は正しく動いた**: 種類別の要約が全点で出た、k6 の時系列の警告 0 件 (旧 mixed.js では U800C100 で 4 回)、窓内のサンプル間隔 139〜154 s / 160 s、invalid 0。
- **全 8 点で失敗 0・取りこぼし 0**。最も重い U800C200 (U 192,001 回 + C 48,001 回 / 4 分) も 1 台で回る。p95 は U 11.5〜11.7 ms、C 11.9〜12.4 ms。
- **15 万件 vs 約 49 万件 (各点の始まりの投稿数 S15 = 15.0〜22.2 万、S49 = 49.0〜56.2 万)**: スケール対象の合計は U400 +1.4%、U400C100 −0.1%、C200 +1.5%、U800C200 +0.3%。nginx・post-storage・compose-post は ±1.5% 以内。
  - **例外: user-timeline-service が投稿のある点で +5〜8 m** (C200 で 65 → 73 m = +12.3%、U400C100 +1.7%、U800C200 +1.6%)。投稿のたびに、その人の投稿一覧 (mongo の 1 文書) に 1 件足す処理が、一覧が長いほど重くなるためと見ている (user-timeline-mongodb も +30〜35%)。未確認。
  - DB は U400 で −14%、C200 で +14%、U800C200 で +9% (url-shorten-mongodb・user-timeline-mongodb が +11〜35%、memcached は U400 で −21% = state-smoke3 と同じ傾向)。
- メモリ: 61 万件で home-timeline-redis 2,701Mi / 6,144Mi、memcached 682MB / 1024MB・追い出し 0、user-timeline-mongodb 199Mi。本番の 1 格子の終わり (48.6 万件) では余裕あり (`../warm-smoke/posts-estimate-grid-c200.csv`、見積もり 36%)。
- 限界: 各 1 回、1 台のみ。S49 側の点は投稿を 49 万件まで一気に入れた後なので、memcached の中身の状態は本番 (15 万から徐々に増える) とは違う。

## 決定 (2026-12-08)
- ユーザ「了解」(案 (i) で進めてよいかの問いへの返答) → **C 軸は 0/50/100/200 で本番を組む**。user-timeline-service の増加は限界として記録し、解析で投稿数との関係を確かめる。
