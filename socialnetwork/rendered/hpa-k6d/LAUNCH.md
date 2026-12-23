# SN 全体 HPA (hpa-k6d) (2026-12-03、ユーザ指示「やってみよう」→「max五台くらいになるようにしてほしい」「スケール出来るのは、13台じゃなかったっけ」)
これまでの HPA (hpa-test〜hpa-k6c) は CPU limits 100m で nginx が先に詰まり、ほぼ nginx しか増えなかった。今回は limits を広げたうえで 13 サービスに HPA を付け、nginx 以外も増えるかを見る。

## 設定
- マニフェスト `sn-test-hpa5.yaml` = `../cap-k6/sn-test-cap80.yaml` (limits 12800m、nginx・media-frontend の init は手元保存分 `../dsb-fork-0d49cb4d37/` から写す) から次だけ変更:
  - 13 サービスの CPU requests = 800 回/s・公式配合 60:30:10 での CPU (try4 1 段目、最後 2 分の rate、`../cap-k6/try4/`) ÷ 3、最低 20m。「max 5 台くらい」= 60% 目標なら 800 回/s で約 5 台になる大きさ、と解釈。
    nginx-thrift 912m / post-storage 229m / home-timeline 71m / user-timeline 66m / compose-post 40m / text 23m / user-mention・url-shorten・social-graph・user・unique-id・media・media-frontend 20m。
  - メモリ (try4 で OOMKilled した 2 つ): home-timeline-redis 768Mi → 2048Mi、compose-post-service 128Mi → 384Mi (requests = limits)。
  - DB・memcached・jaeger は 1 台固定・不変。
- HPA `sn-hpa13.yaml`: 13 サービス (処理 11 + nginx-thrift + media-frontend)、CPU 60%、1〜8 台 (上限は 5 台で頭打ちに見えないよう 8)。
- 負荷: k6、CLOSE_EVERY=20、配合 60:30:10、200 → 400 → 600 → 800 回/s、各 4 分・間 60 秒、止めずに全段。周波数固定のまま (12/01 16:10:19 から)。
- スクリプト: `setup80.sh` (cap-k6 から写し)、`run_hpa.sh` (新規)、`watch.sh` (hpa-k6c から)、`watchdog.sh` (cap-k6 から。DB の警告を枠の 8 割に、Ready 落ちは同じ Pod が 2 回続いたら、に変更)。

## 起動
- 2026-12-03T14:07:55+09:00 `MANIFEST=sn-test-hpa5.yaml bash setup80.sh > setup.log 2>&1 && bash run_hpa.sh > run.log 2>&1` と見張り `bash watchdog.sh` を起動。
- 14:09:41 SETUP OK・HPA apply。14:31:21 DONE。取りこぼし 0・失敗 0 (全段)。出力: `steps.csv`、`replicas.csv`、`hpa-timeline.csv`、`k6-200.log`〜`k6-800.log`、`run.log`、`setup.log`、`watchdog.log`。

## 結果 (各段の終わりの台数、公式配合 60:30:10)
| サービス | 200 | 400 | 600 | 800 回/s |
|---|---|---|---|---|
| post-storage | 1 | 4 | 5 | 7 |
| text | 2 | 4 | 5 | 7 |
| compose-post | 2 | 3 | 5 | 6 |
| home-timeline | 2 | 3 | 4 | 6 |
| nginx-thrift | 1 | 3 | 4 | 6 |
| user-timeline | 2 | 3 | 4 | 6 |
| user-mention | 1 | 3 | 3 | 5 |
| url-shorten | 1 | 2 | 3 | 4 |
| social-graph | 8 | 2 | 2 | 2 |
| user | 8 | 1 | 1 | 1 |
| media-frontend・media・unique-id | 1 | 1 | 1 | 1 |

- 800 回/s: p50 6.3 / p95 9.2 ms、ノード CPU 6.51 コア (40.7%)、メモリ 34.7%。Pod 数 27 → 68。
- **nginx 以外も増えた** (処理 11 個のうち 8 個が 4〜7 台)。5 台見込みに対し 6〜7 台 = 予約枠の元にした CPU が rate() の 2 分窓で過小 + HPA の切り上げ、が考えられる (未確認)。
- **social-graph・user の 200 回/s で 8 台は準備の名残**: グラフ投入 (登録 962 人 → user、フォロー 37,624 本 → social-graph) の直後に HPA を付けたため、投入中の CPU で最初から 8 台に増え (14:10:45 の最初の記録で既に 8)、縮小は 5 分待つので 400 の段で戻った。次にやるなら投入後に数分空けてから HPA を付ける。
- 見張りは異常なし (再起動・OOM なし)。
