---
name: paused-tasks
description: ユーザが「中断タスク」「タスクに入れておいて」と言った作業の一覧。マシン別 (2026-12-18〜)。デスクトップ (実験機) = 1 SN CLOSE_EVERY=20 (済)・2 周波数を固定しない ρ の実証 (未着手)・3 SN の ρ 前の 5 つ (ほぼ済)・4 SN の ρ の続き・7 SS の ρ 実証 (周波数固定)・8 SS の affinity 再実験。ノートPC (文献・執筆) = 5 A 群の比較表の確認・6 Service Weaver の後続調査
metadata:
  node_type: memory
  type: project
  originSessionId: 79ed5039-ad0e-4c07-9dc8-15de8c3cc2cf
  modified: 2026-11-26T13:49:06.565Z
---

ユーザが「中断タスクとして記録しておいて」と言って止めた作業。再開を頼まれたら、ここの「再開の入口」から始める。終わったら行を消すか「済」と書く。

**マシン別に分ける (2026-12-18 ユーザ「タスクはノートPCとデスクトップで分けておいてもらえる？」)**。番号は通し番号のまま (他のメモリから「タスク 2」等で参照されるため)。
- **デスクトップ** = 実験機 (Linux、MicroK8s、`~/ダウンロード/DeathStarBench`、コミット作者 `mizuki`)。クラスタ・負荷・SN を触る作業はこちら。
- **ノートPC** = Windows (i5-1235U、MicroK8s・DeathStarBench 無し、コミット作者 `mizuki0118`)。文献・執筆・解析など、クラスタが要らない作業。
- 振り分けは Claude の判断 (実験機が要るかどうか)。新しいタスクは登録したマシンの節に足す。どちらのマシンで作業する場合も、始める前に `git pull` する (このファイルは両方で書き換わるため、2026-12-18 に衝突した)。

# デスクトップ (実験機) のタスク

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
- **12/24 新規: 溜まった投稿の数と読みの CPU の本計測 state-sn1** (ユーザ「本計測として短くでいいので実測を行いたい」)。投稿 2・5・8・11・20・50 万件 × U400 × 3 サイクル、約 4 h。計画・スクリプトは `~/ダウンロード/DeathStarBench/rendered/state-sn1/` (PLAN.md・run_state_sn.sh・LAUNCH.md)。**未起動** (スモーク → 本計測、起動はユーザ)。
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

## 7. SS (Sock Shop) の ρ の実証実験 — 周波数固定 (2026-12-18 登録、未着手)
- 経緯: 12/18 ユーザ「ここからは、SSのρの実証実験について進めていきたい」→ 周波数は「固定するでいく」→ affinity も「本番計測も入れておいて」。SS は 11/10 の HPA スモーク (Java の台数暴走で中止) から止まっていた。
- 現状 (すべて `sockshop/experiments/`、索引 `EXPERIMENTS.md`): ρ 本測定 mix-cpu3b (11/07〜08、180/180 点、**周波数非固定** → 持ち越さない)。参考値 front-end ρ 0.290、購入側 6 つ ≈0、catalogue は β≈0 (閲覧専用、g 0.119、front-end との Δg 3.33〜3.54)。同居の組 (11/10 暫定、5 アーム): ①購入側 6 つ ②front-end+catalogue ③front-end+user ④orders+user ⑤orders+payment。マニフェストはアーム 1 だけ (`sockshop/variants/arm1/`)。
- 再開の入口 (順に):
  - **12/20 進んだこと**: 基準配合の比は ρ の後に決める (ユーザ)。周波数固定の耐久スモーク stress2 完了 (`sockshop/experiments/PLAN-ss-stress2.md`、上限 購入 b50 / 混合 b35v35・b22v55・b19v95 / 閲覧 v200、front-end は 850〜950 m で直線から外れる)。次 = この上限の内側で ρ の格子を確定 (ユーザ判断待ち)。
  - **12/23 進んだこと**: ρ の計測の設計を確定 → 計画書 `sockshop/experiments/PLAN-ss-rho-pin1.md` (mix-cpu4b)。14 点 (front-end 予測 ≤800 m、b0v0 なし)・1/2 台同じ点・6 サイクル・シャッフル (種つき)・CLOSE_EVERY=20・k6 digest 固定・PIN_CHECK・JVM 既定・2 台の慣らしは延ばさない・主 = 1 台の ρ・基準 = 購入サービスの枠を大きく (値は ρ の後)。解析は生カウンタ差分 + OB・SN と同じ除外規則 + 再起動の確かめ。スモーク smoke-ss-pin を 12/23 に起動 (結果は EXPERIMENTS.md)。次 = スモーク確認 → 本走 (約 17 h、ユーザが起動を決める)。
  - [x] **12/24 済**: ρ を周波数固定で測り直した (mix-cpu4b、14 点 × 1/2 台 × 6 サイクル、除外 0)。1 台 (主) front-end 0.250、2 台 (参考) 0.258。`sockshop/experiments/analysis-rho-ss4b.txt`。2 台は Java が後の点ほど下がる (shipping −8.5%/点)。
  - [~] **12/24 基準配合を決定 = b40v100・3 台 (枠 = D1÷1.5)**。枠の表・マニフェストは未作成、外挿の確かめ (基準を台数固定で実測) は未決。`sockshop/experiments/PLAN-ss-hpa1.md` §4。(旧: 固定条件の ρ から枠と基準配合を作り直す)
  - [~] **12/24 HPA 実証の配合の案 (未確定)**: b40v100・b0v200・b50v0・b30v200・b60v50。根拠 `sockshop/experiments/predict_mix_ss.py` → `analysis-predict-mix-ss.txt`、計画 `PLAN-ss-hpa1.md` §5。**12/24 ユーザ「一旦その後はタスクとして」で中断。残りのタスク**:
    - [ ] 7a. 配合 5 つを確定する (案のまま or 変更)
    - [ ] 7b. サイクル数を決める (仮: 分離 12 + 同居 5 アーム × 3 = 135 点 ≈ 50 h)
    - [ ] 7c. 基準 b40v100 を 1・2・3 台固定で実測するか決める (アヌビス推奨、約 2〜3 h、外挿の確かめ)。やるなら新しい計画書
    - [ ] 7d. payment が許容幅で 2 台に居座ったときの対応をスモーク前に決める (アヌビス案: ÷1.6)
    - [ ] 7e. 基準 b40v100 で HPA スモーク (アヌビス必須: 分離・同居 × 3 サイクル、1 台開始) → 予測の事前登録
    - [ ] 7f. 枠の表 (rightsize) とマニフェスト・HPA の作成、hpa-pair-ss.sh / edge-traffic-ss.sh に CLOSE_EVERY=20
    - [ ] 7g. 計画書の書き直し (アヌビス指摘: 「基準 3 台」の条件付け、OB・SN との違いの開示、前回比の分解)
  - [ ] **affinity の本番測定** (→ タスク 8)。
  - [ ] Java の台数暴走の対策 (アヌビス推奨 = readiness 180 s + scaleUp 安定化 120 s・Percent 100/60s + WARM 300 s + 暴走の印を付けて全件報告、`km2/approach/related_work.md` §9.16)。11/10 の readiness 180 s だけでは shipping が 12 台まで増えた。
    - **12/18 ユーザ方針 (ノートPCで検討)**: ①HPA の増設窓 (scaleUp stabilizationWindow) は「かなり大きくしてみてもいい」「増えるのが遅れるのは仕方ない」→ 値は未決 (案 120〜180 s)。窓を伸ばすなら WARM も伸ばす・OB との差は対照か取り直しで埋める。②枠は下限ではなく「基準の負荷を重くして枠を大きくする」→ **12/18 さらに具体化: ρ の格子で購入 b を強めて (相対的に購入寄りに) 基準も購入寄りにし、購入側の枠をおのずと大きくする** (ユーザ「ρの実験で、bの負荷を強めて、相対的にかかる負荷を強めるのがいい」)。試算 (非固定 mc3b、÷1.5): shipping 19→36 (b64)→54m (b96)、queue-master 18→34→51、payment 9→17→25、carts/orders 約 2〜3 倍。閲覧 v を下げると catalogue の枠は 98→61m に縮む。front-end 1 台は b64v160 で 1.02 コア (頭打ち約 1.04) → 格子の上限は周波数固定の耐久スモークで先に決める (固定で β が増え容量が下がる見込み)。課題: 1 台の front-end は約 1.04 コアで頭打ちなので、重い基準では D1 (1 台の実測) が取れない (回帰式 c+βb+νv から出すか 2 台合計で測る)、ρ の格子も基準を囲むよう広げる、ノード容量の確認。代わりに SN と同じ ÷1.0 (基準 2 台) にする手もある。試算 (非固定 mc3b): shipping の枠 19m (今) → 36m (2 倍・÷1.5) / 53m (2 倍・÷1.0)、150m の跳ねは 805% → 421% / 281%。跳ねの正体は未確認 (GC 有力、慣らし 300 s 後でも出た = 初回コンパイルではない)。案 a (JVM スレッド数の明示) は未決。
    - **12/18 ユーザ決定「回帰の式で外挿しよう。それが一番理にかなっている」**: front-end は Node.js 単一スレッドで 1 台約 1.04 コアが上限 (周波数固定でさらに下がる見込み)。購入寄りの重い基準配合で 1 台を実測すると front-end が頭打ちになり、通る負荷が減るので**全サービスの D1 が実測できない** → 基準配合の D1 は全サービスとも ρ の回帰式 (c + β·b + ν·v) から算出し、枠 = D1 ÷ 1.5。ρ の格子 (1 台) は頭打ちの手前に収める。外挿の確かめ (案、未決): 格子の範囲内で直線の当てはまり (R²・残差の曲がり) を見る / 基準配合を 2 台で 1 回実測して式と比べる。複数プロセス化 (独自イメージ) と front-end だけ台数を増やす案は不採用。
    - **12/18 ユーザ決定 (時間設計)**: 「計測時間は伸ばした方がいい。台数が揺れたとき面倒なことになる」「ウォームアップももう少し伸ばしていい」「基本的に時間設計はOBと揃えなくてもいい。アプリケーションによって計測時間が異なるのは研究の限界である」。値は増設 180 / 減少 120 / WARM 600 / MEAS 600 s で計画書 `sockshop/experiments/PLAN-ss-hpa1.md` を作成 (12/18 ユーザ「一旦その時間で計画書を作っておいて」、WARM はスモークで確かめる)。根拠の集計 = 台数固定 mc3b の Java の跳ねは最長 39 s (shipping)・49 s (queue-master)、HPA スモークでは約 80〜100 s に見えた (`sockshop/experiments/analyze_spike_runs.js` → `analysis-spike-runs.txt`)。
    - **配合 (ρ の格子・基準配合) の決定 — 12/18 中断、未決** (ユーザ「一旦配合決定をタスクに入れておいて」)。Claude の提案 (ユーザ未回答): ①格子 (1 台) と基準配合は役割が別 — 格子 = β・ν を測る、上限は 1 台の front-end の頭打ち / 基準 = 枠を決める、式から算出、大きさの上限はノード容量。基準を k 倍すると枠はほぼ k 倍 (変えるのは比と大きさ)。②格子は OB (17 点) と同じ考え方: 購入だけ・閲覧だけ・混ぜた点、頭打ちの線を越える角は入れない三角形、購入寄りに厚く。③購入・閲覧の上限は周波数固定の耐久スモークで決める。再開の入口 = 提案への可否 → 耐久スモークの刻みと打ち切り条件。計画書 `sockshop/experiments/PLAN-ss-hpa1.md` §4・§5。
  - [ ] 同居の方法: SS は全サービスがポート 80・固定名で相手を呼ぶ → OB pairsQ2 / SN (12/16) と同じ「ぶつかる側だけ待ち受けを変え、Service の targetPort を変える」で localhost にするか決める。アーム ②〜⑤ のマニフェストを作る。
  - [ ] catalogue が購入の経路に乗らない (構造的ゼロ) ことをソースで確認 (SN は 12/14 にコードで確認済み)。
  - [ ] HPA 実証の本番 (OB pdist-k3 / SN と揃える: 分離 12 サイクル → 同居 3 サイクル、冷却 70℃、窓 300 s)。計画書は新規に作る ([[new-plan-per-experiment]])。
- 関連: [[rho-pair-selection-focus]] [[cpu-frequency-not-pinned]] [[loss-counting-time-average]]

## 8. SS の affinity の再実験 — 予備実験 + 基準配合を考慮した本番 (2026-12-18 登録、未着手)
- 経緯: 12/18 ユーザ「デスクトップのタスクとして、予備実験と基準配合を考慮したaffinityの再実験も入れておいてほしい」。今あるのは試し 1 回だけ (smoke-edge-ss、11/10、b32v160 × 1 回・40 s・非固定、スクリプトが最後の待ちで止まり pcap を手で集計、解析出力なし)。ICTer が SS で評価しているので、同じアプリで比べる数値として本番が要る。
- 試しの値 (サービス間 113 MB に対する割合): front-end↔catalogue 19.5%・front-end↔user 4.9%・orders↔user 4.3%・orders↔payment 1.7%、購入側 6 つの内側 約 8.9%。出所 `sockshop/experiments/smoke/smoke-edge-ss-20261110.csv`。
- 再開の入口:
  - [ ] **予備実験**: `sockshop/experiments/edge-traffic-ss.sh` が最後の待ちで止まる原因を直す + 集計を `edge_pairs_ss.py` の出力 (CSV) として残す形にしてスモーク 1 回。k6 の Pod が対応表に無かった (front-end → other 18.5 MB) のも直す。
  - [ ] **基準配合**: タスク 7 で作り直した基準配合 (固定条件) で測る。配合を変えると affinity も変わるので、HPA 実証で使う配合も数点測るか決める (SN は U400C100 の 1 点・3 回だった)。
  - [ ] 周波数固定・1 台・分離・HPA 無し、3 サイクル以上。数え方は OB edge-traffic / SN edge-sn と同じ (送り手の Pod だけ、IP バイト両方向)。DB 宛ては同居の対象外として別に示す。
- 関連: [[edge-traffic-measurement]] [[icter-affinity-replication]] [[rho-pair-selection-focus]]

# ノートPC (文献・執筆) のタスク

## 5. A 群 (同居・統合) の比較表の確認 (2026-12-18 登録、ユーザ「タスクに残しておいてほしい」)
- 経緯: 12/14〜 Related Work の 5 群を決定 (A・B・C 確定、D・E は補強として引く) → A 群の未読 3 本 (NotNets・Ghemawat 2023・Fusionize++) を related-work エージェントで精読 → 6 行の比較表 (ICTer・Buzato・Ghemawat・NotNets・Fusionize++・Hassan) を提示し「この内容と『違い』の書き方でよいか」と尋ねたところで止めた。
- 要点: **Ghemawat 2023 は OB を HPA 付きで評価 (分離 78 コア → 全部 1 プロセス 9 コア)**。「OB をまとめると CPU が減る」は既出扱いになるので、売りを「部分的な相手選び × HPA の台数の刻み」に絞る。78→28 コアは同居でなく通信方式の差 (§6.1)。
- 再開の入口: 比較表は `km2/approach/related_work.md` §9.38 (と §1.2・§6.3.2・§6.3.3)。ユーザに表を見せ直し、直す行を聞く → 確定したら §1〜§5 (2026-06 の古い主張のまま) の書き直しを**相談しながら**進める (ユーザ指示 12/14)。
- 併せて未決: D 群 (計測の作法) の候補 4 項目 (反復回数・HPA 手順・周波数固定・limits) のどれを論文に入れるか (§9.37)。§0 の必要度 (◎16・○31・△残り) は Claude の案で未確定。
- 関連: [[related-work-structure]] [[pitch-scale-affinity]]

## 6. Ghemawat の後続 (Service Weaver) に部分的な同居の評価があるかの調査 (2026-12-18 登録、未着手)
- 理由: 後続 (SoCC 等) で部分的な同居・自動配置を評価していると、A 群の差分「部分的な相手選びを扱わない」が弱まる。
- 再開の入口: related-work エージェントに依頼 (Service Weaver の論文・技術報告、Ghemawat 2023 の前向き引用)。結果は §6.3.2 と §9.38 に足す。Fusionize IC2E 2022・Konflux の本文も未読 (引用するなら読む)。
- 関連: [[related-work-structure]]
