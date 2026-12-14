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
- smoke2 (12/14 21:07、事前投入 15 万件) 実行中。次 = smoke2 の確認 → ユーザの合図で本番 (約 4 時間)。投稿は 1 サイクルで約 65 万件増え、memcached は約 66 万件であふれ始める見込み (点ごとに memstats を記録)。

関連: [[paused-tasks]] [[rho-pair-selection-focus]] [[deathstarbench-local-clone]] [[new-plan-per-experiment]] [[loss-counting-time-average]]
