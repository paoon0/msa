---
name: sn-coloc-sn1
description: SN で ρ=∞ (投稿専用) の相手と nginx を同居させる HPA 試し実験 coloc-sn1 (2026-12-14〜)。ρ の分母≈0 問題・W・s・g の結論も
metadata:
  type: project
---

**ρ の分母≈0 の結論 (2026-12-14、rho-sn1 の解析から)**
- SN の 12 サービス中、読み (U) の経路に乗るのは nginx・post-storage・user-timeline の 3 つだけ (コードで確認: `rho.js:77` → `wrk2-api/user-timeline/read.lua` → ReadUserTimeline → PostStorage ReadPosts。投稿 C は compose → user/text(→url-shorten, user-mention)/unique-id/media/post-storage/user-timeline/home-timeline(→social-graph))。残り 9 つは β≈0 で ρ=ν/β が −2539〜+569 と無意味。U だけで呼ばれるサービスなら ρ=0 になる。
- g=β/ν は壊れないが、構造上は 0 で、拾っているのはノード干渉の漂い (social-graph +14% など) だけ。
- W = 配合範囲での ln(各サービス CPU 比) の max−min。経路の違う組 (両方×投稿専用) は W 8〜154、両方どうし 1.2〜5.9、投稿専用どうし ≤1.3 → 「経路が違う組は Δρ=∞」扱いはデータと整合。弱点: 範囲依存・点を足すと増える一方・環境効果が混ざる・損そのものではない。
- 取り分 s=ρx/(1+ρx) は ρ の単調変換で補助ラベル止まり (アヌビス)。
- 詳細と執筆メモは `km2/approach/related_work.md` §9.33。

**coloc-sn1 (経路が違う組を同居させて損を見る、ユーザ「規模は3時間くらいの簡単なもの」)**
- 組 A nginx+compose-post、組 B nginx+home-timeline。アーム sep / coloc-compose / coloc-htl。枠 nginx 1367・compose 97・htl 30 m (1 台 U400C100 の CPU ÷1.5)。HPA ContainerResource 70%、窓 30/30 s、1〜8 台、各点 1 台開始、慣らし 300・計測 240 s。配合 U400C100/U200C200/U800C100。予測損: U200C200 で約 2.7 コア (nginx が引きずられる)、U800C100 で 0.19/0.06 コア。
- 計画 `PLAN-v2.md` (本番)、`PLAN-smoke1.md`・`PLAN-smoke2.md` (試し)。記録 `LAUNCH.md`。すべて `~/ダウンロード/DeathStarBench/rendered/coloc-sn1/` (リポジトリ外・未 push)。
- smoke1 (12/14 18:21) は 3 点で中止: 台数を 1 台に戻した直後、compose が消えた home-timeline Pod への古い接続で HTTP 500 → 疎通確認を 5 回再試行に修正。分離 U200C200 は予測どおり (nginx 2/compose 4/htl 4.3)。分離 U400C100 の nginx が 1.6 台 (予測 3) = 事前投入 2 万件で読みが軽いため。
- smoke2 (12/14 21:07〜22:18、事前投入 15 万件) 6 点完了・疎通の再試行なし。分離の nginx が予測より 1 台少ない (U400C100 2 台・U200C200 1 台): CPU が rho-sn1 より 7〜8% 低く、÷1.5 の枠は基準 2.14 台分で境目から 7% しか余裕がなかった。U200C200 の損 約 4.1〜4.3 コア。結果は coloc-sn1/LAUNCH.md。本番 (PLAN-v2) は未実施で、上の 5 組の実験に切り替える方向。

関連: [[paused-tasks]] [[rho-pair-selection-focus]] [[deathstarbench-local-clone]] [[new-plan-per-experiment]] [[loss-counting-time-average]]

**次の実証実験の組 (2026-12-15 ユーザ確定「ここの中でaffinityが求められる組み合わせは、ペアに確定する」)**
- 候補の表 (読みどうし 3 組 + 経路違い 読み 3 つ × compose/text/home-timeline) のうち、affinity (edge-sn、U400C100・1 台・IP バイト両方向) が 0 でない 5 組: nginx+user-timeline 719 MB (Δρ 0.399)、post-storage+user-timeline 716 MB (Δρ 0.216)、compose+post-storage 21.5 MB、compose+nginx 17.1 MB、compose+user-timeline 4.8 MB (経路違い = Δρ ∞)。外れたのは nginx+post-storage (0) と text・home-timeline × 読み (0)。
- **枠の式 (2026-12-16 ユーザ「基準を2台にしたのは、基準で3台にすると枠が小さすぎてノイズに台数が左右されやすい」)**: 基準配合で 2 台・1 台あたり 50% = 枠 = 1 台の CPU。OB (÷1.5、3 台) と式が違うことは方法節で開示 (related_work.md §9.33)。後から配合を見て 1.3 台分を選ぶ案はユーザ指摘で不採用。
- **2026-12-16 ユーザ決定**: 計測窓は OB に合わせて 300 s (coloc-sn1 は 240 s)。回数は分離 12 サイクル・同居 3 サイクル (OB pdist-k3 と同じ)。配合・アームの組み方は相談中。慣らし 300 s は smoke2 で初期の立ち上がりが約 110 s で終わることを確認 (窓内の変化は境目の揺れ)。
- **2026-12-16 ユーザ決定「ローカルホスト経由で」**: 同居させた 2 つの間の呼び出しだけ localhost (OB pairs*・front3 と同じ。coloc-sn1 は Service 経由だった)。ポートは OB pairsQ2 と同じ形 (12/16 ユーザ「この案ですすめて」で決定): ぶつかる側だけ同居アームの中で待ち受けを変え、Service は外向き 9090 のまま targetPort を変える (他の呼び手・分離は無変更)。
- 未決: 配合・アームの組み方、アームごとの作り直し。nginx 以外は全サービス 9090 で待ち受け → nginx を含まない 3 組はポート変更が要る (各サービスは自分と呼び先のポートを service-config.json から読む。サービスごとの ConfigMap と Service を揃えて変える)。
- **2026-12-16 ユーザ決定 (OB との揃え)**: (B) 分離 12 サイクルを先にまとめて回し、その後に同居 3 サイクル (OB pdistk3sep3 → pair3 と同じ)。(C) 各点の前に冷却待ち COOL_TEMP 70℃ (OB pdist-k3 と同じ。OB の ρ 測定 mix-cpu5 も 70℃・最長 600 s + 点の後 60 s 休み、SN の ρ 測定 rho-sn1 は冷却も休みも無し)。(D)「OBで取得していた指標は全て取得して。見落としはないように」→ bundle-vs-loss2.sh の results / timeline / events / times / raw の全列を SN 版に写す (適さないものは報告)。HPA を付ける範囲 (OB は redis-cart 以外の全 Deployment = 10 サービス) は未決。SN の k6 も CLOSE_EVERY=20 (OB と同じ、12/16 に私が「毎回張り直し」と誤って説明し訂正)。
- **2026-12-16 ユーザ決定**: ペアに入らないサービスにも HPA を付ける (OB と同じ = DB・キャッシュ以外の全 Deployment。枠は同じ式で rho-sn1 から作る)。冷却待ち 70℃ は入れる、点の後の休みは入れない。
- 2026-12-17 coloc-sn2: 同居もアームごとに立て直す (REBUILD_EACH_ARM=1) と決定。**未了タスク: 本番では Δρ が小さい組も入れる** (ユーザ指示。今の 5 組は Δρ 0.216 以上と ∞ のみ)。記録 rendered/coloc-sn2/LAUNCH.md。
- 2026-12-17 coloc-sn2 スモーク完了: smoke2 (私のバグ ARM 未復元で 0 点中止) → smoke2b (分離 5/5、同居切替で ConfigMap 名の大文字 pA がサーバに拒否され中止) → smoke2c (同居のみ 15/15、05:58 完了)。20 点とも取りこぼし・失敗 0、start_ok/frames_ok/localhost_ok 1、冷却待ち 0 s。教訓: マニフェストは --dry-run=server で検査する。印: 枠の小さい social-graph・unique-id 等が窓の中で台数変化 (partial_pods)。記録 rendered/coloc-sn2/LAUNCH.md。
- 2026-12-17 アヌビス点検 2 回目 = 条件付きで本番へ (事前登録必須、Δρ 有限の組は今の配合で全部 損 0 予測)。ユーザ決定: 近い組として compose+text (pD)・compose+unique-id (pE) を追加 (g≈0 どうし)。本番 約 31 h の見込み。pD・pE は未スモーク。
- 2026-12-17 coloc-sn2 配合を変更: 基準 U400C100 のまま、U400C100/U800C0/U0C200/U200C200/U800C50 (OB と同じく片方 0 を含む)。冷却待ちは既定で入っている。新配合と pD・pE は未スモーク。
- 2026-12-18 smoke3 完走 (30 点、見込み 35/35)、アヌビス点検 3 回目 = 条件付き go (Δρ 有限の組は今の配合で区別不可 = 二択の主張まで)。ユーザ「指紋を取ってから本計測でいい」→ PREREG-main.md・analyze_main.py の sha256 を run.log に残して main1 起動。サービス別 CPU 合計 (途中 Pod で過大) は coloc_point.py から削除 (12/18 ユーザ指示)、CPU は主張に使わない。
- 2026-12-19 main1 完走 135 点: 予測どおり 104/104 (議論の余地あり 1 = pA cyc3 U800C0 compose+pstore が 3→2 に一時減)。経路同じ = 損 0、経路違い = 基準以外で全回 +2 台。記録 = rendered/coloc-sn2/LAUNCH.md「main1」。未了: Δρ 小の組 (12/17 タスク)、アヌビスの結果点検、rendered/ は git 外 (コミット先未決)。
- **2026-12-24 用語の決定 (ユーザ)**: 「経路が同じ/違う」→「**反応する負荷が同じ/違う**」。nginx・post-storage・user-timeline は「読みでも投稿でも動く」(「読み」だけではない)、compose 等 9 つは「投稿だけで動く」。
