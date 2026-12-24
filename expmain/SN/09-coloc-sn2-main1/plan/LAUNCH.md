# coloc-sn2 の起動記録

## smoke1 (試し、2026-12-16)
- ユーザ指示「一度長めのスモークをとってみてほしい」(2026-12-16)。計画 `PLAN-smoke1.md`。Claude が起動。
- 起動 2026-12-16 16:55 頃 / ログの START 2026-12-16T16:56:11+09:00。コマンド原文:
  ```
  D=/home/mizuki/ダウンロード/DeathStarBench/rendered/coloc-sn2; mkdir -p $D/smoke1; cd $D && OUT=$D/smoke1 SEP_CYCLES=1 COLOC_CYCLES=1 nohup bash $D/run_coloc2.sh > $D/smoke1/nohup.log 2>&1 &
  ```
- 設定は本番と同じ (既定値): 配合 5 つ、WARM/MEAS 300/300、開始 1 台、冷却 70℃、分離 → 同居 (pA pB pC)。違いはサイクル数 (分離 1・同居 1) だけ。
- 起動前の状態: no_turbo=1、exp namespace に Pod なし、sn-test は coloc-sn1 smoke2 の残り (立て直しで消える)。ファイルの sha256 は run.log の先頭。
- 結果: **中止** (DONE (中止) 2026-12-16T17:31:37+09:00、2/20 点)。分離の 3 点目 U400C50 の点の始めの疎通確認で、読みが 5 回続けて HTTP 500 → 止める条件で停止。
  - 原因: 前の点 U800C50 で post-storage が 3 台になり、台数を 1 台に戻した直後、user-timeline の C++ の接続の溜め置きに消えた Pod への接続が残っていた (user-timeline のログ「Failed to read posts from post-storage-service」、nginx のログ「Get user-timeline failure: No more data to read.」)。失敗した接続は 1 回ずつ捨てられ、停止後に 3 回試すと 3 回目で 200 になった。
  - 済んだ 2 点 (分離 U400C100・U800C50) は status=ok、取りこぼし 0、start_ok・frames_ok・k6 イメージ 1。台数 (窓の時間平均): U400C100 は処理サービス 12 個が 2.0 台 (media-frontend 1)、U800C50 は nginx・post-storage・user-timeline 3.0、他は 1.0。
  - 直したこと (smoke1 の後、2026-12-16): run_coloc2.sh の疎通確認を 1 秒おき最大 SMOKE_TRIES=60 回に (試した回数を arm-checks に残す)、点の終わりに HPA の yaml を保存、立て直しの関数化と REBUILD_EACH_ARM (1 = 同居でもアームごとに立て直す) を追加、立て直しごとに全 Pod の imageID を保存。coloc_point.py に namespace 別 CPU 秒 (ns_cpu_sec_by_ns)・コンテナ別メモリの最大 (mem-all.csv) を追加、start_ok の判定区間を k6 開始の 30 s 前〜15 s 後に広げた。smoke1 時点の版は scratchpad に控え (run_coloc2.sh.smoke1 / coloc_point.py.smoke1)。

## 決定 (2026-12-17)
- ユーザ「アームごとに作り直すようにしよう」→ 同居でもアームごとに立て直す (REBUILD_EACH_ARM=1)。smoke2・本番とも。
- 主張の形: ユーザ「ρは近いほど損が出にくく、差が大きいほど損が出やすい指標ではある。その実証実験であるため、主張は特に必要ない。ただ、どう転んでも考察は出来る」→ 対照の組は足さず、現在の 5 組のまま。
- **本番へのタスク (ユーザ 2026-12-17「本計測ではΔρが小さいペアも入れるとタスクに入れておいて」)**: 本番では Δρ が小さい組 (近い組) を加える。候補探しと決定は本番の計画書の前に行う (今の 5 組は Δρ 0.216 以上と ∞ のみ。nginx+post-storage は Δρ 0.183/0.175 だが affinity 0 で外した)。
- ユーザ「点ごとの HPA の中身は不要 (15 秒ごとの時系列で十分)」「namespace 別の CPU 秒 不要」(2026-12-17) → run_coloc2.sh の HPA yaml の保存と、coloc_point.py の ns_cpu_sec_by_ns 列を外した (外す前の版は scratchpad の run_coloc2.sh.pre1217 / coloc_point.py.pre1217)。コンテナ別のメモリの最大 (mem-all.csv) は判断待ち。

## smoke2 (試し、2026-12-17)
- ユーザ指示「スモークの2回目をお願い」(2026-12-17)。計画 `PLAN-smoke2.md`。Claude が起動。
- 起動 2026-12-17 00:56 頃 / ログの START 2026-12-17T00:56:38+09:00。コマンド原文:
  ```
  D=/home/mizuki/ダウンロード/DeathStarBench/rendered/coloc-sn2; mkdir -p $D/smoke2; cd $D && OUT=$D/smoke2 SEP_CYCLES=1 COLOC_CYCLES=1 REBUILD_EACH_ARM=1 nohup bash $D/run_coloc2.sh > $D/smoke2/nohup.log 2>&1 &
  ```
- smoke1 との違い: REBUILD_EACH_ARM=1 (同居もアームごとに立て直す)、疎通確認の再試行 (SMOKE_TRIES=60)、HPA yaml・namespace 別 CPU を外し、メモリの最大・imageID・start_ok の区間は 12/16 の直しのまま。
- 起動前の状態: no_turbo=1、exp namespace に Pod なし、sn-test は smoke1 の残り (立て直しで消える)、promq Running、ディスク空き 801G。ファイルの sha256 は nohup.log の先頭。
- 結果: **中止** (DONE (中止) 2026-12-17T01:09:02+09:00、0/20 点)。立て直し・投入 15 万件・温めは正常に終わったが、直後のアーム切り替えで「arm-setup.yaml が無い」で停止。
  - 原因 (私のバグ): 12/16 に立て直しを関数 rebuild() にまとめたとき、中で ARM=setup にしたまま元に戻していなかった (smoke1 の前の版は関数でなかったので起きなかった。オフラインの試験はこの道を通っていなかった)。
  - 直したこと: rebuild() の始めで ARM を控え、終わりで戻す (run_coloc2.sh)。関数だけを取り出してクラスタに触れずに試し、ARM=pA が戻ることを確認。データには影響なし。出力 smoke2/ は中止の記録として残す。

## smoke2b (smoke2 のやり直し、2026-12-17)
- smoke2 の中止 (上記の私のバグ) を直して、同じ設定・計画 (`PLAN-smoke2.md`) で起動し直し。Claude が起動。
- 起動 2026-12-17 01:09 頃 / ログの START 2026-12-17T01:09:37+09:00。コマンド原文:
  ```
  D=/home/mizuki/ダウンロード/DeathStarBench/rendered/coloc-sn2; mkdir -p $D/smoke2b; cd $D && OUT=$D/smoke2b SEP_CYCLES=1 COLOC_CYCLES=1 REBUILD_EACH_ARM=1 nohup bash $D/run_coloc2.sh > $D/smoke2b/nohup.log 2>&1 &
  ```
- 結果: **中止** (DONE (中止) 2026-12-17T02:30:24+09:00、分離 5/5 点は完了、同居 0/15)。
  - 分離 5 点: 全点 取りこぼし (窓) 0、start_ok・frames_ok・k6 像 1、冷却待ち 0 s (開始 40〜48℃)。点の始めの疎通の試行は 投稿 1〜6 回・読み 1〜3 回で通った (smoke1 の中止を起こした型は再試行で吸収)。台数 (窓の時間平均): U400C100 全 2.0 (media-frontend 1)、U800C50 nginx/pstore/utl 3.0 他 1.0、U400C50 nginx/pstore/utl 2.0 他 1.0、U200C100 nginx/pstore/utl 1.0 他 2.0、U400C200 nginx/pstore/utl 2.0・投稿側 3.0 (social-graph 3.111・unique-id 3.556 は窓の中で変化、status=partial_pods=2)。投稿は最大 450,412 件。
  - 中止の原因 (私のバグ): 同居 pA への切り替えで、ConfigMap の名前 nginx-lua-c2pA などに大文字が入っており、K8s のサーバ側で拒否された (名前は小文字のみ)。12/16 の検査はクライアント側のドライランだけで、サーバ側の名前の検査を通していなかった。
  - 直したこと: make_manifests.py で名前の末尾を小文字 (c2pa・c2pb・c2pc) にして作り直し。変わったのは arm-pA/pB/pC.yaml の ConfigMap の名前とその参照だけ (他の生成物はバイト一致)。全アームの yaml をサーバ側のドライラン (--dry-run=server、変更なし) で検査して通過。直す前の版は scratchpad の pre-lower/。

## smoke2c (同居の部分だけのやり直し、2026-12-17)
- smoke2b で分離 5 点は済んだので、同居 (pA → pB → pC、各アームの前に立て直し) だけを同じ設定で回す。Claude が起動。
- 起動 2026-12-17 02:31 頃 / ログの START 2026-12-17T02:31:58+09:00。コマンド原文:
  ```
  D=/home/mizuki/ダウンロード/DeathStarBench/rendered/coloc-sn2; mkdir -p $D/smoke2c; cd $D && OUT=$D/smoke2c PHASES=coloc COLOC_CYCLES=1 REBUILD_EACH_ARM=1 nohup bash $D/run_coloc2.sh > $D/smoke2c/nohup.log 2>&1 &
  ```
- 結果: **実行 (完了)**、DONE 2026-12-17T05:58:45+09:00、15/15 点 (pA・pB・pC × 5 配合)。smoke2b の分離 5 点と合わせて、本番の設定の 20 点が揃った。
  - 全 15 点: 取りこぼし (窓) 0、失敗率 (窓) U・C とも 0、Pending・FailedScheduling 0、start_ok・frames_ok・k6 像 1、localhost_ok 1、冷却待ち 0 s (開始 39〜43℃、最高 54℃)、再起動 0 (smoke2b も 0)。Lua の書き換え確認 OK (pA・pB。pC は nginx を含まないので対象外)。
  - 点の始めの疎通の試行: 投稿 1〜8 回、読み 1〜4 回で通過 (台数を減らした直後の古い接続を吸収)。
  - localhost の接続 (計測中): nginx→user-timeline 18〜65 本 (pA)、nginx→compose 28〜49 本 (pB)、compose→post-storage 2〜4 本 (pA)、user-timeline→post-storage 2〜9 本 (pB)、compose→user-timeline 2〜5 本 (pC)。
  - 予約 (窓平均) の最大 10.7 コア。memcached の最大 622 MB / 1024 MB、あふれ 0 (smoke2b 615 MB、0)。メモリの最大は home-timeline-redis の 約 2.0 GB (上限 6 GiB)。投稿の最大 450,416 件。
  - status に印が付いた点 (中止ではない): 窓の中で台数が変わった枠の小さいサービス (social-graph・unique-id・text・user-mention) による partial_pods (pA U400C200、pB U200C100・U400C200・U400C50、pC U400C200)、pC U400C200 の mode_tie:social-graph (最頻値が 2 つ)、pA U400C200 の invalid_pods:user-mention=1 (CPU の記録が 2 個未満の Pod。2026-12-17 アヌビス点検で訂正: 記録は窓の始めから 3.99 s の 1 個だけ = 窓の始めに消えた Pod。その Pod の CPU は合計から外れる)。
  - 台数 (窓の時間平均) は 1 回だけの値なので主張には使わない。見た目では、同居 Pod が相方に引かれて分離より多い台数になる点があった (例: pA U800C50 の compose+post-storage 3.0 [分離 compose 1.0]、pB U200C100 の nginx+compose 2.0 [分離 nginx 1.0]、pC U800C50 の compose+user-timeline 3.0 [分離 compose 1.0])。
- 表 (2026-12-17、ユーザ「結果を表にして」): `python3 smoke2_table.py` → `smoke2-summary.csv` (smoke2b の分離 5 点 + smoke2c の同居 15 点、値は results.csv のまま。台数は小数第 2 位、CPU 秒は第 1 位に丸めて表示)。
- 窓の中の台数の揺れ (2026-12-17): 20 点中 5 点、枠の小さい social-graph・unique-id・text・user-mention だけ (同居させた 4 つは 20 点とも不動)。ユーザ「大きいサービスが揺れていないのでそのままでいい。揺れが大きいサービスはまた考察で考えるので記録しておいて」→ 設定は変えない。点ごとの動きは km2/approach/related_work.md §9.36 の最後の項目。
- アヌビス点検 2 回目 (2026-12-17、ユーザ「スモークの結果から、本実験に進める実験設計になっているかをアヌビスに精査してもらってほしい」): 条件付きで進める。要点は km2/approach/related_work.md §9.36 の最後。訂正: (1) 上の invalid_pods は窓の始めに消えた Pod。(2) 15 秒ごとの時系列は短い増減を見落とす (pB U400C200 の home-timeline は 259.9 s から 4 台目がいるのに時間平均 3.0、pC U400C200 の social-graph は cpu-raw に 6 Pod・時系列の最大 4)。どちらも組の外。(3) Claude の報告の訂正: 損が出た向きは compose が引かれた (+0.15〜0.29 コア) と nginx が引かれた (+2.05) のほかに、post-storage が引かれた +0.549 (pA U400C200・U200C100) と user-timeline が引かれた +0.249 (pC 同じ 2 配合) がある。

## 決定 (2026-12-17、アヌビス点検 2 回目の後)
- ユーザ「compose + unique-idとcompose + textを加えよう」→ 同居アームを 2 つ足す: pD = compose+text (affinity 28.0 MB、Δg 0.0008)、pE = compose+unique-id (affinity 4.5 MB、Δg 0.0145 = 投稿だけで動く組の中で最大)。どちらも ρ は定義外 (両方 g≈0)。g からの見込みは 5 配合とも台数がそろう (損 0)。
- 変更 (Claude): make_manifests.py に pD・pE を追加し sep-restore.yaml に text・unique-id の Deployment と Service を追加、coloc_point.py の PAIR に text・uniqid を追加 (results.csv に列が増える)、run_coloc2.sh の COLOC_ARMS の既定を "pA pB pC pD pE" に。作り直した生成物のうち pA〜pC・hpa・base-c2・frames はバイト一致。arm-pD/pE・hpa-pD/pE・sep-restore をサーバ側ドライラン (--dry-run=server、変更なし) で検査して通過。直す前の版は scratchpad の pre-pDE/。
- pD・pE はまだ実機で 1 点も回していない。本番の所要の見込み: 分離 12 サイクル 約 13.8 h + 同居 5 アーム × 3 サイクル 約 17.3 h = 約 31 h (smoke2c の 1 アーム 69 分から)。
- 注意: unique-id (枠 12m) は smoke2b/2c で 5 点中 3 点、窓の中で台数が揺れた。同居すると揺れが同居 Pod の台数に乗りうる (アヌビス推奨 6「揺れで起きた引きずりを別区分に」の対象)。

## 決定 (2026-12-17、配合の変更)
- ユーザ: 基準は U400C100 のまま (「基準をU200C50にできない？」→ 検討の後「いややめとく。基準はU400C100でいい」)。「OBと同様に、片方が0になる配合も含めたい」→ 案 (OB pdist-k3 の 基準/片方だけ×2/寄せた配合/混合 の形) に「その5配合でいこう。また、冷却待ちは念のため入れておいて」。
- 新しい 5 配合: **U400C100 (基準) / U800C0 (読みだけ) / U0C200 (投稿だけ) / U200C200 (投稿寄り) / U800C50 (混合)**。外した: U400C50・U400C200・U200C100。5 つとも rho-sn1 の測定点そのもの。投稿の C の合計 550 → 1 アームの投稿の最大 約 48 万件 (rho-sn1 の範囲 約 49 万件の中)。
- run_coloc2.sh の MIXES の既定を変更 (直す前は scratchpad の run_coloc2.sh.pre-mix5)。名前の読み取り (U800C0 → 800 0、U0C200 → 0 200) と、率 0 の流し口を作らない rho.js・空欄にする coloc_point.py は確認済み。
- 冷却待ち: 既に入っている (COOL_TEMP=70、COOL_MAX_WAIT=600、各点の前)。変更なし。
- 見込み (rho-sn1 の 1 台の係数、HPA の許容幅と 1 台からの増え方を入れた試算): U800C0 = 読み 3 台・compose 等 1 台、U0C200 = 読み 1 台・compose 等 3 台、U200C200 = 読み 1 台 (utl 0.70 は境目 0.77 の手前)・compose 等 3 台、U800C50 = 読み 3 台・compose 等 1 台。Δρ が数値の 2 組と pD・pE は全配合で損 0、compose を含む 3 組は基準以外で引きずる。
- 注意: 片方が 0 の配合では、呼ばれない同居の組の localhost の接続が 0 本になる (例: U800C0 の compose を含む組) → localhost_not_seen の印が付くのは想定どおり (止めはしない)。
- U800C0・U0C200・U200C200 と pD・pE はまだ実機で回していない。

## smoke3 (試し、2026-12-17)
- ユーザ「おすすめの配合で行こう」(スモークの範囲「全部 = 分離 + pA〜pE を 1 サイクルずつ」をおすすめとして示した後)。計画 `PLAN-smoke3.md`。Claude が起動。
- 起動前: coloc_point.py の列追加を smoke2c の pA U400C100 の点で再計算して確認 (scratchpad の cp3test、値は smoke2c と一致、text 2.0 台・86.1 m、unique-id 2.0 台・11.7 m)。no_turbo=1、exp に Pod なし、sn-test に Job なし、promq Running、空き 800G。
- 起動 2026-12-17 20:02 頃 / ログの START 2026-12-17T20:02:16+09:00。コマンド原文:
  ```
  D=/home/mizuki/ダウンロード/DeathStarBench/rendered/coloc-sn2; mkdir -p $D/smoke3; cd $D && OUT=$D/smoke3 SEP_CYCLES=1 COLOC_CYCLES=1 REBUILD_EACH_ARM=1 nohup bash $D/run_coloc2.sh > $D/smoke3/nohup.log 2>&1 &
  ```
- 結果: **実行、完走** (DONE 2026-12-18T02:54:30+09:00)。30 点 (分離 5 + 同居 25) すべて取りこぼし 0・失敗 0、start_ok / frames_ok / k6 像はすべて 1、Pending・FailedScheduling 0、冷却待ちはすべて 0 s (開始時 39〜50℃、最高 58℃)、予約の最大 10.68 コア、投稿数の最大 480,415。表: `smoke3_table.py` → `smoke3-summary.csv` (30 点)・`smoke3-pairs.csv` (組 × 配合の損)。
  - 損 (窓の時間平均の台数、分離は同じ配合の 1 回): 読みの組 (nginx+utl・pstore+utl) と pD (compose+text)・pE (compose+unique-id) は全配合で 0 (pE U0C200 の −3 m は分離の unique-id が 3.28 台に揺れた分)。compose の入った 4 組は基準以外の 4 配合すべてで引きずり: U800C0/U800C50 で compose が 3 台に引かれ +292 m、U0C200/U200C200 で相手が 3 台に引かれ compose+pstore +1098 m・nginx+compose +4100 m・compose+utl +498 m。事前の見込み (読みの組と pD/pE は 0、compose の組は基準以外で引きずる) と一致。
  - localhost_not_seen (localhost_ok=0) は 4 点: pA U800C0 (compose→pstore 0 本)・pA U0C200 (nginx→utl 0 本)・pB U800C0 (nginx→compose 0 本)・pC U800C0 (compose→utl 0 本)。いずれもその経路の負荷が 0 の配合なので見込みどおり。pD・pE の接続は全 10 点で 1〜5 本。
  - 揺れ (窓の中で台数が変わった): 小さい枠のサービス (unique-id・user-mention・text・url-shorten・media・home-timeline・user) のみで 9 点。4 組のサービス (nginx・compose・utl・pstore) は全点で整数台数のまま。pE U0C200 に mode_tie:user-mention-service。partial_pods (窓の途中で生まれた/消えた Pod) は 13 点。
  - 値に補正・加工はしていない (表の丸めは表示だけ)。

## 変更: コンテナ CPU の合計を消した (2026-12-18、smoke3 の後・本番前)
- ユーザ「その間違いのある計算は消しておいて」。coloc_point.py から、Pod ごとの「差 ÷ 時刻差」を足したサービス別 CPU (results.csv の cpu_nginx_mc〜cpu_uniqid_mc の 6 列、cpu-all.csv の cpu_mc 列、ログの「CPU nginx=…」) を削除。窓の途中だけいた Pod を窓全体にいたように数えて過大になる (アヌビス点検 3 回目で最大 +55%)。
- 残したもの: 生カウンタ (cpu-raw.csv)、partial_pods の数、pod_max_over_mean (Pod ごとの平均の最大 ÷ 平均)、throttle_pct_max。合計は解析側で在窓時間の重み付きで出す。
- 確認: smoke3 の pA U400C100 の点を scratchpad (cpsumtest) で集計し直し、消えたのは 6 列だけ、他の列は一致 (k6_image_ok と point_status だけ違うのは、試験で K6_IMAGE の環境変数を渡さなかったため)。
- smoke2b/2c/3 の既存の CSV には古い列が残っている (消していない)。元のファイル: scratchpad の coloc_point.py.pre-cpusum。

## main1 (本番、2026-12-18)
- ユーザ「いや一旦もう指紋を取ってから本計測でいい」(アヌビス点検 3 回目「条件付き go」の後、配合はいまの 5 つのまま = 案 A)。計画 `PLAN-main.md`、事前登録 `PREREG-main.md`、解析 `analyze_main.py` (smoke3 で試して損 [m] 35 行一致)。Claude が起動。
- 指紋 (sha256、run.log の先頭): PREREG-main.md 4b0827fd96413c8c…、analyze_main.py e9a1cc8db37a1687…、PLAN-main.md 96a773c7ef9aacd4…。
- 起動前: no_turbo=1、exp に Pod なし、他の実験なし、空き 799G。
- 本番に入っていないもの: 「Δρ が小さい組を加える」(12/17 のタスク、上の「本番へのタスク」) は今回入っていない。アヌビス推奨のうち同居の後の分離・Δρ の段階を見る配合・ノード CPU/softirq の生カウンタも入れていない。
- 起動 2026-12-18 04:50 頃 / ログの START 2026-12-18T04:50:30+09:00。コマンド原文:
  ```
  D=/home/mizuki/ダウンロード/DeathStarBench/rendered/coloc-sn2; mkdir -p $D/main1; cd $D && OUT=$D/main1 SEP_CYCLES=12 COLOC_CYCLES=3 REBUILD_EACH_ARM=1 nohup bash $D/run_coloc2.sh > $D/main1/nohup.log 2>&1 &
  ```
- 結果: **実行、完走** (DONE 2026-12-19T11:44:52+09:00)。135 点 (分離 60 + 同居 75)。取りこぼし 0・start_ok 135/135・Pending 0・再起動 0、冷却待ち最大 1 s・最高 57℃、予約の最大 10.68 コア、投稿の最大 480,418。
  - 事前登録の解析 (`analyze_main.py main1`、指紋 e9a1cc8d… が起動時と一致) → `main1/main-sep-baseline.csv`・`main-pairs.csv`・`main-pairs-summary.csv`・`main-cpu-weighted.csv`。同居 105 個 (7 組 × 5 配合 × 3 回) = 有効 104 / 議論の余地あり 1 / 除外 0。**予測どおり 104/104**。
  - 分離 12 回: 組の 6 サービスは全配合で 12/12 回同じ最頻値 (sd 0)。揺れは U0C200・U200C200 の unique-id (平均 3.082 / 3.045) と U200C200 の text (3.014) だけ → pD・pE の損が −0.01〜−0.08 台になるのはこの分。
  - 議論の余地あり 1 件: pA cyc3 U800C0 の compose+pstore (同居 Pod が窓の中で 3 → 2 台に一時減、時間平均 2.889、最頻 3 = 引きずりあり)。
  - 注記: pA cyc1 U800C50 で Prometheus の問い合わせが失敗 (prom_node_failed;prom_cpu_failed) → その点のノード CPU・softirq・コンテナ CPU が欠測。台数は hpa-timeline から取れており、事前登録の除外条件に当たらないので有効のまま。
  - localhost_not_seen は負荷の無い経路 (U800C0 の投稿経路・U0C200 の読み経路) だけ。値に補正・加工なし。
