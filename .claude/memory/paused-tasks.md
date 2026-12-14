---
name: paused-tasks
description: ユーザが「中断タスク」「タスクに入れておいて」と言った作業の一覧。再開するときはここから。1 = SN の CLOSE_EVERY=20 HPA 確認 (済)、2 = 周波数を固定しない ρ の実証実験 (未着手)、3 = SN の ρ 計測前に決める 5 つ (12/09 ほぼ済)、4 = SN の ρ 計測の続き (12/09 登録)
metadata:
  node_type: memory
  type: project
  originSessionId: 79ed5039-ad0e-4c07-9dc8-15de8c3cc2cf
  modified: 2026-11-26T13:49:06.565Z
---

ユーザが「中断タスクとして記録しておいて」と言って止めた作業。再開を頼まれたら、ここの「再開の入口」から始める。終わったら行を消すか「済」と書く。

## 1. 【済 2026-12-02】SN: k6 → nginx を OB と同じ CLOSE_EVERY=20 にして HPA の 4 回目の確認 (2026-11-26 中断)
- 12/02 実行済み: 117 回/s、nginx 偏り 1.10、律速は nginx 100m × 5 台。記録 `~/ダウンロード/DeathStarBench/rendered/hpa-k6c/LAUNCH.md`。DB 系メモリは 768Mi (`sn-test-mem768.yaml`)。
- 経緯: 11/24 ユーザ「Nginxは…OBと同じ頻度で張り直しにして欲しい」→ 11/26「snでもCLOSE_EVERY=20 をしてほしい」→ 準備まで済んだところで「中断タスクとして記録しておいて。先に OB の周波数を固定しない実験をしたい」。
- 済: `~/ダウンロード/DeathStarBench/rendered/hpa-k6c/` に mixed.js (要求 20 回に 1 回 Connection: close)・k6-job.yaml (env CLOSE_EVERY=20)・watch.sh・LAUNCH.md (手順と見るもの)。グラフ投入 `rendered/sn_init_graph.py`。
- 未: 実行していない。sn-test namespace は 11/24 時点で消えている → 立て直し (約 11 分) + 社会グラフを**全部**投入 (前回 21,232/37,624 本で中断、20 分弱) + HPA + k6 10 分。
- 再開時に決めること: exp に残っている Pod (11/26 時点 Running 11 個) を消すか / nginx の枠 100m のままか / 周波数をどうするか (その時点の OB の決定に合わせる)。
- 論点: 規則はそろうが効き目は同じと限らない (張り直し費用の割合、入口より奥は OB = GRPC_LB・SN = C++ の 10 秒で張り直し) → `km2/approach/related_work.md` §9.25。
- 関連: [[deathstarbench-local-clone]] [[k6-frontend-pod-pinning]]

## 2. 周波数を固定しない条件での ρ の実証実験 (2026-12-01 登録、未着手)
- 経緯: mix-cpu6 (固定しない) で ρ と枠を出した直後に、ユーザ「固定しないバージョンのρの実証実験を、タスクに入れておいて」。
- 想定する中身: pdist-k3 3 回目 (pdistk3sep3 / pdistk3pair3、周波数固定・枠 mc5) と同じ設計を、周波数を固定しないで回す = 分離 12 サイクル + ペア 6 種 + 3 つ同居。枠は `km2/experiments/rightsizing/rightsize-pdist-k3-mc6.csv` (mc5 のほぼ半分、frontend 488)。起動コマンドの型は `km2/experiments/summer2026/LAUNCH-COMMANDS.md` の pdistk3sep3 の節。
- 済: ρ (`km2/experiments/rightsizing/analysis-rho6.txt`) と枠の表だけ。
- 未: スモーク (新しい枠で載るか・FailedScheduling 0・温度) も本番も未。
- 着手時に決めること: 設計を pdist-k3 3 回目と全く同じにするか / 配合 (近い組・遠い組の判定を mc6 の ρ でやり直すか) / 温度が 90℃ を超える点の扱い / 起動前に `cpufreq.sh status` で no_turbo=0・上限 P 4700 / E 3400 を確認。
- 関連: [[rho-pair-selection-focus]] [[cpu-frequency-not-pinned]] [[loss-counting-time-average]]

## 3. 【ほぼ済 2026-12-09】SN の ρ 計測の前に決める 5 つ (2026-12-03 登録)
- 12/09: ①〜④ は済 (格子 U 0/200/400/800 × C 0/50/100/200、本計測 rho-sn1 完了)。⑤ のうち DB 対象外と解析の事前登録 (`~/ダウンロード/DeathStarBench/rendered/rho-sn/PREREG.md`) は済。**残り = 同居ペア候補・nginx・最低 20m の扱い** → 4 へ引き継ぎ。
- 経緯: アヌビス審査 (ユーザ「ローの計測に必要な情報に対して欠けているものをアヌビスに審査してもらってほしい」) → ユーザ「まずこの5つをタスクに入れておいてほしい」。詳細と根拠は `km2/approach/related_work.md` §9.33。
- [x] ① 測る状態 → **12/03 決定・確認済み**: 事前に約 11 万件投稿して飽和させてから測る (ユーザ「では飽和させてから計測しよう」)。post-storage-memcached は -m 512。state-smoke (2 万→11 万件で +39.7%) と state-smoke2 (11 万→20 万件で −0.1%、立て直し後 +1.1%) で確認、記録 `~/ダウンロード/DeathStarBench/rendered/state-smoke2/LAUNCH.md`。残り: 作り直しの単位 (サイクルごと案) と、各点の前後の投稿数の記録は ④ と一緒に。元の項目: 事前投稿の件数 (案 1 人 110 件以上 = 約 10.6 万件)、状態を戻す単位 (点ごと / サイクルごと)、各点の前後で投稿数を記録。確かめのスモーク案 = 同じ配合を 2 万件と 11 万件で 1 回ずつ。
- [x] ② 軸の数 → **12/07 決定: 2 軸 = U (ある人の投稿一覧の読み) と C (投稿)** (ユーザ「負荷は二軸のUとCの二つにしよう」)。H は使わない。帰結: home-timeline-service は投稿でしか動かず ρ=0 側、user-timeline-service は読みと投稿の両方。表 `~/ダウンロード/DeathStarBench/rendered/hu-split/load-matrix.csv`。未決: 事前投稿の件数 (U は 1 人 110 件必要。Poisson 見積もりで 11 万件は 304 人不足・応答 98.8%、13 万件 11 人、15 万件 0 人 → 15 万件案、未提案のまま決定待ち)。以下は経緯 (**12/05 ユーザ「このタスクは後に残してもいい？」→ 後回し**。③の格子はこれ次第なので③より先に決める。④・⑤は先に進められる。おすすめは案 A + H:U を外した確認点 2〜3 点と説明済み。12/06 hu-split: 飽和状態では H と U は合計 CPU が同じ (2984 vs 2982 m)、比で動くのは home-/user-timeline-service だけ → 2 軸の弱点はこの 2 つに限られる。OB の buy/view は自作の流れで「既定値を借りた」ではない (12/06 訂正済み)): HPA 実験で需要をどう動かすかから 2 軸 (案 A: H:U=2:1 の読み + 投稿) か 3 軸か。2 軸なら H:U を外した確認点 2〜3 点。
- [ ] ③ 格子と投稿の予算 (**12/07 追加決定**: 台数ごとに立て直す (ユーザ「念のため立て直すでいく」)・事前投稿 15 万件 (「15万でいいよ」)・メモリ不足で落ちる点は想定しない (「実験として成り立たないので、考えない」)。**未決**: 1 サイクルで約 17 万件たまる (投稿の合計 700 回/s・点 × 240 s 想定) ので 6 サイクル続けると約 116 万件 → home-timeline-redis 約 5.9GiB (枠 6144Mi) と memcached 1024MB 超えの見込み → サイクルごとに立て直す案を提示中。**12/08**: 2 台スモーク (two-smoke) 問題なし・Pod 偏り post-storage 最大 1.5 倍。C を 0/50/100/200 に広げる案 (i) の確認 (c200-smoke): U800C200 も 1 台で OK、15 万 vs 49 万件でスケール対象 ±1.5%、例外 user-timeline-service が投稿点で +5〜8 m (C200 で +12%) → ユーザ判断待ち。本番用の道具 `~/ダウンロード/DeathStarBench/rendered/rho-sn/` (rho.js・setup_rho.sh・cpu_window.py、試運転済み)。**12/07 warm-smoke**: 角の点 U800C100 は 1 台で取りこぼし 0、時間設計案 = 格子の最初に読みだけ 4 分・各点 60+180 s・休みなし・6 サイクル 14.9 時間 (提案中、`~/ダウンロード/DeathStarBench/rendered/warm-smoke/LAUNCH.md`)。立て直しの単位は「格子ごと」で決定 (サイクル内に 1 台と 2 台の格子、各格子の前に立て直し)。旧: **12/07 格子だけ決定**: ユーザ「1はそれで行こう」= OB と同じ形の格子、U 0・200・400・800 回/s × C 0・25・50・100 回/s、(0,0) を除く 15 点。1 台で回るかはスモークで要確認。予算 (台数ごとに立て直す案 a、事前投稿 15 万件) と落ちた点の規則は説明中・未決): 1 サイクルの累計投稿数が redis (home-timeline 2048Mi)・mongo・memcached (実際は既定 64MB) に収まるか。OOM・再起動のあった点は除外する規則。
- [ ] ④ 計測の仕組み: OB の measure-mix-cpu.sh の SN 版 (WARM/MEAS・生カウンタ・種類別成功数・Pod 別 CPU・周波数の記録)。
- [ ] ⑤ 事前登録: 同居ペア候補・nginx・DB・最低 20m の扱いを ρ を見る前に決める。**12/07 DB は対象外と決定** (ユーザ「データベースはスケーリングの対象外だよね？ならρを測定する必要はなさそう」)。redis の書き出し (RDB) は 12/07 に稼働中の 3 つで停止、立て直しは `state-smoke3/sn-test-state3-nosave.yaml`。
- 現状 (12/08 01:50): sn-test は c200-smoke の終了状態 (投稿 61 万件・1 台固定・HPA 無し)。本番は格子ごとに立て直すのでこのままでよい。redis 書き出しは ConfigMap ごと停止済み。15 万 vs 32 万件でスケール対象サービスの差は ±1% 以内 (`~/ダウンロード/DeathStarBench/rendered/state-smoke3/LAUNCH.md`)。旧: SN は sn-test に state-smoke2 P3 の状態 (11 万件投稿・1 台固定・HPA 無し) で残置 (12/03 21:44 以降)。12/04 の追加調査 = 読みは 11 万件で応答の 99.6%、投稿は DB 側だけ 10 万件あたり +3% (state-smoke2/LAUNCH.md)。記録 `~/ダウンロード/DeathStarBench/rendered/hpa-k6d/LAUNCH.md`。
- 関連: [[deathstarbench-local-clone]] [[rho-pair-selection-focus]]

## 4. SN の ρ 計測の続き (2026-12-09 登録、ユーザ「この続きはタスクとして残しておいておける？」)
- 済: 本計測 `~/ダウンロード/DeathStarBench/rendered/rho-sn1/` (6 サイクル × 1/2 台 × 15 点、180 点すべて ok、除外 0)。アヌビス点検 → 解析 `rho-sn/analyze_rho_sn.py` → `rho-sn1/analysis-rho-sn.txt`・`.csv`。
  ρ (1 台) nginx 0.170 / post-storage 0.353 / user-timeline 0.569 (3 組とも区別可)。他 9 サービスは読みの経路外で ρ 定義域外 → 補助 g=β/ν で |g|≤0.017 の「投稿専用」群。media-frontend は呼ばれない。事後の決定は PREREG.md 末尾、記録は `rho-sn1/LAUNCH.md`・`km2/approach/related_work.md` §9.33。
- 再開の入口 (未着手、どれからやるかはユーザが決める):
  - [ ] 同居ペア候補の事前登録 (旧 3 の ⑤ の残り: ペア候補・nginx の扱い・最低 20m)。ρ の近さを 3 サービス + 投稿専用群でどう使うか (投稿専用どうしは g≈0 で全部近い)。
  - [ ] 枠 (requests) を SN の実測から出す (OB の rightsizing と同じ式) → SN の HPA 実験の設計。
  - [ ] アヌビス「注意」の宿題: (a) ノード負荷の交絡 (U×C 交互作用が全サービスで正。k6 を別ノード / P コア限定で切り分けるか) — 現状は限界として書くだけ、(b) 2 台で Pod 偏り 0.55〜0.59 (最大 0.79、Thrift 接続固定の疑い) は HPA 実験で効く、(c) 多重比較の補正なし、(d) ρ は 1 台/2 台で区間が重ならない。
  - [ ] アヌビスの検算スクリプト (セッション一時のスクラッチパッド) は未保存 → 必要なら作り直して rho-sn/ に置く (§9.33 TODO)。
  - [ ] コミット (rho-sn/ はリポジトリ外。リポジトリ側は related_work.md §9.33 とこのメモリ)。
- 2026-12-14 進んだこと: 分母≈0 問題の結論 (経路が違う組は Δρ=∞ 扱い、W で補助) と、その検証の試し実験 coloc-sn1 を開始 → [[sn-coloc-sn1]]。
- 関連: [[deathstarbench-local-clone]] [[rho-pair-selection-focus]] [[cpu-frequency-not-pinned]]
