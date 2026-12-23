# 投稿 15 万件と 32 万件で負荷のかかり方が変わるか (state-smoke3、2026-12-07)
ユーザ「そもそも32万件近い状態と、11万件の時とで、負荷のかかり方に違いがないかを見た方が良いと思う」。SN の ρ は U と C の 2 軸・格子 15 点・台数ごとに立て直す案 (a) で、1 台ぶん測ると 15 万 → 約 32 万件までたまる。state-smoke2 は H:U = 2:1 の読みだけを 11 万 vs 20 万件で見ただけなので、32 万件・U・投稿・混ぜた点は未確認。

## 設定 (準備済み、未 apply)
- マニフェスト `sn-test-state3.yaml` = `../state-smoke2/sn-test-state2.yaml` の DB 13 個 (mongodb 6・redis 3・memcached 4) のメモリ枠を 2 倍 (ユーザ「メモリの上限を先にあげれる？　今の二倍にしておいてほしい」)。
  - home-timeline-redis 3072 → 6144Mi、mongodb 6 個 1536 → 3072Mi、social-graph-redis・user-timeline-redis 768 → 1536Mi、post-storage-memcached 1536 → 3072Mi、他の memcached 3 個 128 → 256Mi。
  - post-storage-memcached のキャッシュ `-m 512` → `-m 1024`。他の memcached 3 個は `-m` 指定なし (既定 64MB のまま、枠だけ 2 倍)。
  - memory requests は元から無い (CPU requests 100m のみ) ので、枠を上げても予約は増えない。DB の枠の合計は約 15.4 → 30.8Gi でノード 30GB を名目上超えるが、実使用は 32 万件でも数 Gi の見込み。
- 見張り `watchdog.sh`: DB の警告基準も 2 倍。

## 手順 (`run_state.sh`)
- 立て直し (`setup80.sh`、MANIFEST=sn-test-state3.yaml) → 15 万件まで投稿 (400 回/s) → S15 の 3 点 → 32 万件まで投稿 → S32 の 3 点。
- 3 点 (各 5 分、CPU 窓は k6 開始 +135〜+285 s、生カウンタ差分 `cpuraw.py`、点の間 60 s): U だけ 400 回/s → U 400 + 投稿 50 (計 450 回/s、P_USER=0.888889) → 投稿だけ 100 回/s。各点の前後で投稿数・DB メモリ (`states.csv`) と memcached の stats (`memstats.csv`)。
- 計測の点でも投稿が足される (S15 側 15 万 → 約 19.5 万、S32 側 32 万 → 約 36.5 万)。

## 起動
- 2026-12-07T00:44:09+09:00 (ユーザ「試験は初めて良い」) `nohup bash -c "MANIFEST=sn-test-state3.yaml bash $D/setup80.sh > $D/setup.log 2>&1 && bash $D/run_state.sh > $D/run.log 2>&1" &` (D=/home/mizuki/ダウンロード/DeathStarBench/rendered/state-smoke3) と見張り `bash $D/watchdog.sh`。
- 起動前: 周波数固定 (no_turbo=1)、他の Job なし、空きメモリ 22.1GB (free の available 22,617MB / 31,665MB)。
- 00:45:55 SETUP OK (962 人・37,624 本)、01:38:19 DONE。6 点とも失敗 0・取りこぼし 0 (p95 6.9〜10.2 ms)。見張り 11 回とも異常なし (再起動 0、温度 45〜52℃、no_turbo=1、マシンのメモリ 27〜36%)。
- 投稿数: S15 の 3 点で 150,401 → 195,108、S32 の 3 点で 320,308 → 365,445。memcached 追い出し 0、最大 361MB / 1024MB。DB メモリ最大 home-timeline-redis 1801Mi (枠 6144Mi の 29%)。

## 結果 (`cpu.csv`、m、S15 → S32)
| 点 | スケール対象サービスの合計 | DB の合計 | 全体 |
|---|---|---|---|
| U だけ 400 | 2732 → 2735 (**+0.1%**) | 214 → 188 (−12.1%) | 2945 → 2923 (−0.8%) |
| U 400 + 投稿 50 | 2989 → 2978 (**−0.4%**) | 418 → 500 (+19.6%) | 3408 → 3478 (+2.1%) |
| 投稿だけ 100 | 550 → 554 (**+0.8%**) | 355 → 396 (+11.6%) | 905 → 950 (+5.0%) |

- **スケール対象のサービスは 15 万件と 32 万件で ±1% 以内** (主要: nginx −0.1〜+1.7%、post-storage +0.2〜+1.0%、user-timeline +1.0〜+5.4% (C100 は 36→37 m)、compose-post +0.3〜+3.2%)。
- **DB 側は増える (投稿を含む点で +12〜20%)**。大きいのは home-timeline-redis (U400C50 84 → 168 m、C100 114 → 140 m)、user-timeline-mongodb (+18〜19%)、url-shorten-mongodb (U400C50 +24%)。post-storage-memcached は U400 で 147 → 118 m (−20%、理由未確認)。
- **home-timeline-redis の増え方の原因候補 = RDB スナップショット**: 終了後に確認 (`redis-cli`、redis 6.2.4) すると `save 3600 1 300 100 60 10000` (60 s に 1 万件変更があればディスクへ全量書き出し) が有効、fork 38 回、最後の書き出し 6 s。書き出しの子プロセスは同じコンテナの CPU に数えられ、データが大きいほど重く、窓に入るかどうかで値が揺れる (U400C50 で 2 倍、C100 で +22% と不揃いなのと整合)。永続ボリュームは無いので書き出しは無意味。窓の中の書き出し回数は数えていない (推測)。
- 限界: 各点 1 回。S15・S32 とも計測中に投稿が足される。

## ρ 計測への意味
- 15 万 → 32 万件の範囲 (台数ごとに立て直す案 (a) で 1 台ぶん測る範囲) では、スケール対象のサービスの CPU は変わらない → 格子の点の順番や累積投稿数の影響は無視できる。
- DB を ρ の当てはめに入れるなら (タスク 3 の⑤)、蓄積の影響 (+12〜20%) が乗る。redis のスナップショットを切る (`--save ""`) と揺れの一因を除ける見込み。

## 12/07 決定と設定変更
- ユーザ「データベースはスケーリングの対象外だよね？ならρを測定する必要はなさそう」→ **DB (mongo・redis・memcached) は ρ の対象外** (1 台固定、HPA をかけない)。よって本試験の結論は「スケール対象のサービスには投稿のたまり (15 万→32 万件) の影響はない」で足りる。DB の +12〜20% は限界として記録するだけ。
- ユーザ「書き出さない設定に変更しても問題がないのであれば、設定を変更してほしい」→ 2026-12-07 に稼働中の 3 つの redis (home-timeline・social-graph・user-timeline) へ `redis-cli CONFIG SET save ""` を実行 (再起動なし、データは保持: キー数 962 / 1924 / 962)。確認 `CONFIG GET save` = 空。appendonly は元から no。
  - 問題がない理由: 書き出し先 /data はボリュームではなくコンテナの書き込み層なので、コンテナが再起動すると書き出したファイルごと消える = 復元に使われることがない。
  - 稼働中の変更は redis が再起動すると元に戻る。立て直すときは `sn-test-state3-nosave.yaml` (state3 の 3 つの redis.conf に `save ""` を 1 行足しただけ、dry-run OK、未 apply) を使う。`sn-test-state3.yaml` は本試験の記録として変えない。
- 2026-12-07T17:10:56+09:00 ユーザ「ファイルへの直の変更はそのsaveだけ？　であれば変更しておいても構わない」→ `kubectl diff` で差分が 3 つとも `save ""` の 1 行だけと確認してから、3 つの ConfigMap だけを apply (`redis-nosave-configmaps.yaml` = nosave 版から ConfigMap 3 つを抜き出したもの)。Pod は再起動せず、データ保持。以後 redis が再起動しても書き出さない。
- 2026-12-07 17:21 ユーザ「念のため再起動させて設定が残っているかを確かめてほしい」→ 3 つの redis で (1) コンテナだけ再起動 (`redis-cli SHUTDOWN NOSAVE`、restarts=1) → `CONFIG GET save` = 空、(2) Pod 作り直し (`kubectl rollout restart`、17:21:58) → 3 つとも空。どちらでも「書き出さない」が残ることを確認。
  - 副作用: redis の中身は消えた (キー数 0)。home-timeline の中身は redis にしかないので戻らない。social-graph・user-timeline は mongo が元データ。**sn-test は計測に使える状態ではない → 次の計測の前に立て直す** (nosave 版のマニフェストで)。
