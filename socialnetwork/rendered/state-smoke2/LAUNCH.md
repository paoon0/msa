# 投稿 11 万件で読みの CPU が飽和しているかの確かめ (state-smoke2、2026-12-03)
ユーザ指示「では飽和させてから計測しよう」。前段 `../state-smoke/LAUNCH.md` (2 万件 → 11 万件で読みの CPU +39.7%) を受け、SN の ρ は「事前投稿で飽和させた状態」で測る方針 (中断タスク 3 の①、`~/ダウンロード/msa/km2/approach/related_work.md` §9.33)。その前提 (11 万件で飽和) を確かめる。

## 設定
- マニフェスト `sn-test-state2.yaml` = `../state-smoke/sn-test-state.yaml` から 2 点だけ変更:
  - post-storage-memcached: `args: ["-m", "512"]` (キャッシュ 64MB 既定 → 512MB)、メモリ枠 384Mi → 1536Mi (512MB × 3)。前回 11 万件で memcached が 68Mi = 64MB に張り付き、post-storage-mongodb が 8 → 99m に増えた (あふれと推測) ため。
  - home-timeline-redis 2048Mi → 3072Mi (前回 11 万件で 500Mi → 20 万件で約 0.9Gi 見込み × 3)。MongoDB は 1536Mi のまま (post-storage 286Mi・url-shorten 280Mi @11 万件 → 20 万件で約 0.5Gi、見張りが 8 割で警告)。
- 手順 (`run_state.sh`): 11 万件 → 読み計測 P1 → 20 万件まで足す → P2 → 立て直して 11 万件 → P3。読み計測 = 読みだけ H:U = 2:1・400 回/s・5 分、最初の 2 分はキャッシュを温め、CPU 窓は k6 開始 +135〜+285 s (150 s、生カウンタ差分 `cpuraw.py`)。memcached の当たり・外れ・追い出しを前後で `memstats.csv` (`memstats.py`)。
- 判定の見込み: P1 ≈ P2 なら 11 万件で飽和。P1 ≈ P3 なら時間の経過・立て直しの影響なし。
- 1 台固定・HPA 無し・limits 12800m・周波数固定。

## 起動
- 2026-12-03T21:07:39+09:00 `MANIFEST=sn-test-state2.yaml bash setup80.sh > setup.log 2>&1 && bash run_state.sh > run.log 2>&1` と見張り `bash watchdog.sh` を起動。
- 21:09:26 SETUP OK、21:31:36 立て直し、21:44:58 DONE。読み 120,001 回 × 3 とも失敗 0・取りこぼし 0。再起動・OOM なし。DB メモリ最大 home-timeline-redis 905Mi (枠 3072Mi の 29%)、post-storage-mongodb 459Mi (1536Mi の 30%)。

## 結果 (`cpu.csv`・`states.csv`・`memstats.csv`)
| コンテナ | P1 11 万件 | P2 20 万件 | P3 立て直し後 11 万件 | P2/P1 | P3/P1 |
|---|---|---|---|---|---|
| nginx-thrift | 2041 m | 2054 | 2074 | +0.6% | +1.6% |
| post-storage-service | 522 | 518 | 521 | −0.6% | −0.1% |
| post-storage-memcached | 141 | 131 | 142 | −7.2% | +0.4% |
| home-timeline-service | 106 | 110 | 106 | +4.1% | +0.3% |
| user-timeline-service | 85 | 83 | 84 | −2.5% | −1.1% |
| home-timeline-redis | 28 | 29 | 28 | +1.8% | −0.4% |
| post-storage-mongodb | 20 | 17 | 19 | −12.6% | −2.5% |
| user-timeline-redis | 17 | 15 | 17 | −9.5% | +1.8% |
| user-timeline-mongodb | 5 | 4 | 6 | (数 m) | (数 m) |
| 合計 (k6 除く) | 2981 | 2977 | 3013 | **−0.1%** | **+1.1%** |

- **11 万件で飽和している** (20 万件にしても合計 −0.1%、主要サービスは ±1% 以内)。立て直して同じ手順で作った 11 万件も +1.1% = 手順の再現性あり。前回 (2 万 → 11 万件) の +39.7% と比べて一桁以上小さい。
- 数十 m の小さいコンテナ (mongodb・redis) は ±10% 前後動くが、絶対量は数 m。
- memcached (512MB): 追い出し 0、外れ ≈ 入っている件数 (P1 100,855 外れ / 100,852 件) = 外れは初めて読む投稿の 1 回だけ、使用 156MB (11 万件)・293MB (20 万件)。前回の 64MB では 11 万件の投稿が収まっていなかったことと整合 (前回 post-storage-mongodb 99 m → 今回 20 m)。ただし前回とは窓・温め方が違うので CPU の直接比較はしない。
- 限界: 各状態 1 回。

## 追加調査 (2026-12-04、新しい負荷なし)
ユーザ「飽和状態の計測についてもう少し調査を続けてほしい」。既存のログ・Prometheus の記録・DB の読み取りだけで調べた。再計算 `saturation_check.py`、データ `fill-cpu.csv`・`posts-per-user-P3-110k.csv` (BOM 付き)。
- **応答の大きさで飽和を直接確認**: k6 の受信量は 2 万件 4.2 MB/s → 11 万件 5.8 MB/s → 20 万件 5.8 MB/s (`../state-smoke/k6-A-read.log`・`k6-P*-read.log`)。理論値 (読みの範囲 mixed.js:37 と 1 人あたり投稿数から、応答に入る件数) は 2 万件で飽和の 0.722 倍、実測 4.2/5.8 = 0.724 で一致。11 万件の理論値は 0.9957 倍 (残り 0.4%)。
- 11 万件時点の 1 人あたり投稿数 (P3、user-timeline-mongodb): 平均 114.8・最小 86・110 件未満 305/962 人。足りない人がいても差は 0.4% にとどまる。home-timeline は全員 470 件以上で常に 10 件。
- **投稿の CPU は飽和しない**: 投稿だけ 400 回/s の最中を 60 s 窓で比較 (`fill-cpu.csv`)。合計 2832 m (8〜32k 件) → 2926 (80〜104k、+3.3%) / 2906 (118〜142k) → 2984 (170〜194k、+2.7%)。立て直し後 P3 も 2788 → 2877 (+3.2%) で再現。増えるのは DB だけ: home-timeline-redis 148 → 250 m、user-timeline-mongodb 199 → 242 m、url-shorten-mongodb 160 → 171 m。サービス側 (compose-post・text・nginx など) は ±1% 以内。
- 意味: ρ 計測中に投稿が積み上がっても、読みは変わらない。投稿側は DB の CPU だけが 10 万件あたり約 +3% (合計比) 増える。DB はスケール対象外なので、ρ の当てはめに DB を入れるかで影響が変わる (タスク 3 ⑤)。
- 限界: 投稿の窓は件数を「開始から 400 件/s」で換算した近似。各 1 回 (P3 で再現のみ)。
