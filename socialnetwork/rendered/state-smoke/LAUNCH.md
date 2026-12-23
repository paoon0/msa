# 状態 (たまった投稿数) で読みの CPU が変わるかの確かめ (state-smoke、2026-12-03)
ユーザ指示「同じ配合を、投稿 2 万件と 11 万件の状態で 1 回ずつ回し、CPU の差を見ます…これで一回試してほしい」。アヌビス審査 A1 (`~/ダウンロード/msa/km2/approach/related_work.md` §9.33、中断タスク 3 の①)。

## 設定
- マニフェスト `sn-test-state.yaml` = `../hpa-k6d/sn-test-hpa5.yaml` から MongoDB 6 個のメモリ 768Mi → 1536Mi だけ変更 (DB がパンクしない対策、下)。HPA は付けない (全部 1 台)。CPU requests は hpa-k6d の仮の値のまま (HPA 無しなので台数には効かない)、limits 12800m。周波数固定のまま。
- 手順 (`run_state.sh`): 投稿だけ 400 回/s で 2 万件に → 60 s 休み → 読みだけ (H:U = 2:1、投稿 0) 400 回/s・4 分 → 投稿を 11 万件まで足す → 同じ読みを 4 分。計測中は投稿 0 なので状態は変わらない。
- CPU は窓 [k6 開始 +75 s, +225 s] の生カウンタ差分 (`cpuraw.py`、Prometheus の生サンプル)。投稿数は post-storage-mongodb の post.post を数える。
- **DB のパンク対策**: hpa-k6d 後の実測 (投稿 47,772 件で home-timeline-redis 222Mi、post-storage-mongodb 158Mi、url-shorten-mongodb 165Mi) から 1 件あたり約 3.3〜4.6KB → 11 万件 + 余裕で home-timeline-redis 約 0.6Gi・mongo 約 0.4Gi、×3 で redis 2048Mi (hpa-k6d のまま)・mongo 1536Mi。MongoDB の WiredTiger キャッシュは max(256MB, (枠−1GB)/2) なので 768Mi→1536Mi でも 256MB のまま (振る舞いは変わらない見込み)。見張り `watchdog.sh` は DB メモリが枠の 8 割で警告 (mongo 1536・home-timeline-redis 2048・他 768 に合わせた)。各段で投稿数と DB メモリを `states.csv` に記録。
- memcached のキャッシュは既定 64MB のまま (§9.33 A3、今回は変えない)。

## 起動
- 2026-12-03T20:31:04+09:00 `MANIFEST=sn-test-state.yaml bash setup80.sh > setup.log 2>&1 && bash run_state.sh > run.log 2>&1` と見張り `bash watchdog.sh` を起動。
- 20:32:51 SETUP OK、20:49:09 DONE。失敗 0・取りこぼし 0 (読み 96,001 回 × 2)。再起動・OOM なし、DB メモリ最大 home-timeline-redis 500Mi (枠 2048Mi の 24%)。

## 結果 (読みだけ H:U=2:1、400 回/s、窓 150 s の生カウンタ差分、`cpu.csv`・`states.csv`)
| コンテナ | A 20,401 件 | B 110,001 件 | 差 |
|---|---|---|---|
| nginx-thrift | 1385 m | 1884 m | +36% |
| post-storage-service | 379 | 698 | +84% |
| post-storage-memcached | 103 | 162 | +58% |
| user-timeline-service | 106 | 82 | −23% |
| home-timeline-service | 105 | 106 | +1% |
| post-storage-mongodb | 8 | 99 | 約 12 倍 |
| user-timeline-mongodb | 61 | 5 | −92% |
| home-timeline-redis | 27 | 29 | +6% |
| user-timeline-redis | 26 | 17 | −37% |
| 合計 (k6 除く) | 2217 | 3098 | **+39.7%** |

- **状態で読みの CPU が約 4 割変わる = A1 の対策 (状態を決めて測る) は必要**。
- 向きはサービスで逆: 返す投稿が増える側 (nginx・post-storage) は増え、user-timeline-mongodb は投稿が揃って MongoDB へ探しに行かなくなり −92%。
- post-storage-mongodb が 8 → 99m: post-storage-memcached のメモリが 43 → 68Mi で既定キャッシュ 64MB に届き、外れた分が MongoDB に行ったと見られる (§9.33 A3。ヒット率は未記録 = 推測)。
- 限界: 各 1 回だけ。B は必ず A の後 (時間順の交絡は分けられない)。memcached のヒット率・種類別の返却件数は未記録。
