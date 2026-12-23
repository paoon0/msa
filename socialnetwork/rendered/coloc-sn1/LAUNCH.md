# coloc-sn1: 起動コマンドの控え (雛形。**まだ何も走らせていない**。走らせたら下の「実行記録」に原文・時刻・結果を書く)

計画: **`PLAN-v2.md` (最新)**。`PLAN.md` は第 1 版として残している。駆動: `run_coloc.sh`。解析: `analyze_coloc.py`。マニフェストの生成: `make_manifests.py` (作り直すとき以外は不要)。
実験を走らせるのはユーザ。Claude は起動しない。

## 起動前の確認 (見るだけのコマンド)
```sh
D=/home/mizuki/ダウンロード/DeathStarBench/rendered
cat /sys/devices/system/cpu/intel_pstate/no_turbo      # 1 であること (周波数固定。0 なら bash /home/mizuki/ダウンロード/msa/km2/experiments/shared/cpufreq.sh status を見て固定する)
kubectl get pods -n sn-tools                           # promq が Running (無ければ run_coloc.sh が作る)
kubectl get job -n sn-test                             # k6rho が残っていないこと (立て直しで namespace ごと消えるが念のため)
df -h /home | tail -1                                  # 空き容量 (本番 2 サイクルの出力は数百 MB 見込み: cpu-raw.csv が最大)
cd $D/coloc-sn1 && for f in *.yaml; do kubectl apply --dry-run=client -n sn-test -f $f >/dev/null && echo "ok $f"; done   # マニフェストの検査 (apply はしない)
```

## 試し (配合 2 つ × 3 アーム × 1 サイクル。WARM・MEAS は本番と同じ。約 1 時間 15 分の見込み)
2026-12-14 ユーザ決定 (アヌビスの点検後): 試しも本番と同じ長さの窓で、アームは 3 つとも、配合は U400C100 と U200C200 の 2 つ。投稿の事前投入と温めだけ短くする。
見込みの内訳: 立て直し 約 1.8 分 + 投入 20000 件 約 1 分 + 温め 1 分 = 約 4 分、切り替え 3 回 × 約 2 分、点 6 つ × 約 11 分 (慣らし 300 s + 計測 240 s + k6 の起動終了 約 30 s + 台数戻し・結果書き出し 約 1.5 分)。
```sh
D=/home/mizuki/ダウンロード/DeathStarBench/rendered; mkdir -p $D/coloc-sn1/smoke1
nohup bash -c "CYCLES=1 MIXES=\"U400C100 U200C200\" PREFILL=20000 PREWARM=60 OUT=$D/coloc-sn1/smoke1 bash $D/coloc-sn1/run_coloc.sh" > $D/coloc-sn1/smoke1/nohup.log 2>&1 &
```
見ること: run.log の `アーム確認` が 3 アームとも OK (compose HTTP 200)、hpa-timeline.csv に 3 つの Deployment の行が入る、results.csv に 6 行 (timeline_samples が約 14 個)、
cpu-all.csv の nginx-thrift 行に 2 つのコンテナ (同居アームでは相手のコンテナも)、events/ に SuccessfulRescale の JSON、memstats.csv に点の前後の行、run.log の先頭に sha256 の一覧。
(投稿の事前投入を 20000 件にするので、memcached の様子や user-timeline の CPU は本番と違う。傾向確認のみ。)

## 本番 (2 サイクル、既定。約 4 時間の見込み)
内訳: 立て直し (12.3 分: 立て直し 1.8 + 投入 6.4 + 温め 4.1。rho-sn1 の phases.csv の平均) × 2、切り替え 6 回 × 約 2 分、点 18 × 約 11 分。
```sh
D=/home/mizuki/ダウンロード/DeathStarBench/rendered; mkdir -p $D/coloc-sn1/run1
nohup bash -c "OUT=$D/coloc-sn1/run1 bash $D/coloc-sn1/run_coloc.sh" > $D/coloc-sn1/run1/nohup.log 2>&1 &
```
既定値 (PLAN-v2.md): CYCLES=2、**START_REPLICAS=1**、**WARM=300**、MEAS=240、MIXES="U400C100 U200C200 U800C100"、SEED=20261214、PREFILL=150000、PREWARM=240 (U400)。
アームの順: 奇数サイクル = sep → coloc-compose → coloc-htl、偶数 = coloc-htl → coloc-compose → sep (ARMS_ODD で変えられる)。

## 解析 (終わってから)
```sh
cd $D/coloc-sn1/run1 && python3 -I $D/coloc-sn1/analyze_coloc.py results.csv > analysis-coloc.txt
```

## 索引・記録 (CLAUDE.md の記録規則)
- 走らせたら `/home/mizuki/ダウンロード/DeathStarBench/rendered/` 側の SN の索引 (あれば) と `km2/approach/related_work.md` §9 に行を足す。
- 取り直し・中止もこの下に消さずに残す。

## 実行記録
(まだ無し)

### smoke1 (試し) 2026-12-14
- ユーザ「了解。では実験を始めていいよ」を受けて Claude が起動。計画 `PLAN-smoke1.md` (本番の計画は `PLAN-v2.md`)。
- 起動 2026-12-14T18:21:01+09:00、ログの START 2026-12-14T18:21:01+09:00 (RUN_COLOC START、cycles=1、arms sep→coloc-compose→coloc-htl、mixes U400C100 U200C200、start_replicas=1、warm 300 s、meas 240 s、prefill 20000、prewarm 60 s)。
- コマンド原文:
```sh
D=/home/mizuki/ダウンロード/DeathStarBench/rendered; mkdir -p $D/coloc-sn1/smoke1 && date -Is && nohup bash -c "CYCLES=1 MIXES=\"U400C100 U200C200\" PREFILL=20000 PREWARM=60 OUT=$D/coloc-sn1/smoke1 bash $D/coloc-sn1/run_coloc.sh" > $D/coloc-sn1/smoke1/nohup.log 2>&1 &
```
- 結果: **中止** (DONE (中止) 2026-12-14T18:56:26+09:00)。6 点中 3 点 (sep U400C100・sep U200C200・coloc-compose U400C100) を完了、4 点目 coloc-compose U200C200 の点の始めの疎通確認で compose が HTTP 500 → 「点の始めの台数戻し・Endpoints が揃わない」で止まった。
  - 原因: compose のログ「Failed to write home timeline to home-timeline-service」(ComposePostHandler.h:353)、nginx のログ「compost_post failure: No more data to read」。home-timeline を 1 台に戻した直後、compose が消えた Pod への古い接続を使った (推定)。同居の設定の誤りではない (直前の 2 回の確認は 200)。
  - 対処 (2026-12-14、Claude): run_coloc.sh の疎通確認を最大 5 回・3 秒おきの再試行に変更 (bash -n OK)。
  - 分かったこと: (1) 3 アームの切り替え・Endpoints・記録 (hpa-timeline・events・memstats・sha256) は動いた。(2) sep U200C200 は nginx 2.0 / compose 4.0 / home-timeline 4.3 台で予測 (2/4/4) とほぼ一致。(3) **sep U400C100 の nginx は窓の平均 1.6 台 (予測 3)**: nginx の利用率が 1 台で 41% → 85% とゆっくり上がった。事前投入 2 万件では読みの応答が軽い (hu-split と同じ) ため、点の間に投稿がたまるにつれて重くなったと推定 → 試しの事前投入 2 万件では nginx の台数を予測と比べられない。(4) キャッシュは最大 23 万件・357 MB、追い出し 0。

### smoke2 (試し、やり直し) 2026-12-14
- ユーザ「了解。それではもう一度始めよう」を受けて Claude が起動。計画 `PLAN-smoke2.md` (smoke1 からの変更 = 事前投入 15 万件・疎通確認の再試行)。
- 起動 2026-12-14T21:07:37+09:00、ログの START 2026-12-14T21:07:38+09:00 (cycles=1、mixes U400C100 U200C200、prefill 150000、prewarm 60 s)。
- コマンド原文:
```sh
D=/home/mizuki/ダウンロード/DeathStarBench/rendered; mkdir -p $D/coloc-sn1/smoke2 && date -Is && nohup bash -c "CYCLES=1 MIXES=\"U400C100 U200C200\" PREFILL=150000 PREWARM=60 OUT=$D/coloc-sn1/smoke2 bash $D/coloc-sn1/run_coloc.sh" > $D/coloc-sn1/smoke2/nohup.log 2>&1 &
```
- 結果: **実行 (6 点すべて完了)**、DONE 2026-12-14T22:18:31+09:00。点の始めの疎通確認は 7 回とも 1 回目で 200 (再試行なし)。取りこぼし・失敗・FailedScheduling すべて 0。
  - 台数 (窓の時間平均): sep U400C100 nginx 2.0 / compose 3.0 / htl 2.79、sep U200C200 nginx 1.0 / compose 4.0 / htl 4.86、coloc-compose U400C100 同居 3.0 / htl 2.29、coloc-compose U200C200 同居 4.14 / htl 4.29、coloc-htl U200C200 同居 4.0 / compose 5.0、coloc-htl U400C100 同居 2.29 / compose 3.0。
  - nginx は予測 (U400C100 で 3、U200C200 で 2) より 1 台少ない。分離 nginx の CPU 1913.9 m (rho-sn1 は約 2050 m) → 1913.9 / (0.7 × 1367) = 2.00 でちょうど境目。U200C200 は 1023 m = 1 台 75% (許容幅内で 1 台のまま)。coloc-htl U400C100 では nginx 1 Pod あたり合計 2296 m と点によって ±20% 揺れた。
  - 損 (この回の分離と比べた試算、m): coloc-compose U400C100 +1367 / U200C200 +4310、coloc-htl U200C200 +4075 / U400C100 +376。U400C100 は対照のつもりが、分離 nginx が 2 台に落ちたため損が出た。
  - キャッシュ: 最後に 584,062 件・904 MB (上限 1024 MB)、追い出し 0。投稿は最後に 636,415 件。本番 1 サイクル (9 点) ではあふれる見込み。
