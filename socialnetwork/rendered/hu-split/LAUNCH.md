# 飽和状態での H だけ・U だけの重さ (hu-split、2026-12-06)
ユーザ「回してみて」。前の会話で、try4 の「nginx で H は U の 4.6 倍」(`../cap-k6/LAUNCH.md`、800 回/s) は投稿約 2 万件 (U の応答がほぼ空) で測った値なので、飽和状態では差が小さいはずと説明し、確かめを提案した。中断タスク 3 の② (2 軸か 3 軸か) の判断材料。

## 設定
- 状態: state-smoke2 P3 のまま (投稿 110,401 件、memcached 512MB は温まった状態、1 台固定・HPA 無し・limits 12800m)。マニフェスト `sn-test-state2.yaml` (写し、apply はしていない)。周波数固定 (no_turbo=1、P 2100 / E 1500 MHz)。
- 手順 (`run_hu.sh`): H だけ (P_HOME=1) → 60 s 休み → U だけ (P_USER=1)。各 400 回/s・5 分、CPU 窓は k6 開始 +135〜+285 s (生カウンタ差分 `cpuraw.py`)。state-smoke2 の読み計測と同じ条件なので、P3 (H:U = 2:1) と並べられる。
- 見張り `watchdog.sh` (state-smoke2 から写し、setup.log 待ちを外した)。

## 起動
- 2026-12-06T00:50:58+09:00 `nohup bash /home/mizuki/ダウンロード/DeathStarBench/rendered/hu-split/run_hu.sh > /home/mizuki/ダウンロード/DeathStarBench/rendered/hu-split/run.log 2>&1 &` と見張り `bash /home/mizuki/ダウンロード/DeathStarBench/rendered/hu-split/watchdog.sh`。
- 01:02:28 DONE。H・U とも 120,001 回、失敗 0・取りこぼし 0。見張りは 3 回とも異常なし (再起動 0、温度 44〜47℃、no_turbo=1)。投稿数は 110,401 のまま。memcached 追い出し 0。

## 結果 (`cpu.csv`、比較は `../state-smoke2/cpu.csv` の P3)
| コンテナ | H だけ | U だけ | P3 (H:U = 2:1、12/03) | 2/3·H + 1/3·U |
|---|---|---|---|---|
| nginx-thrift | 2145 m | 2040 | 2074 | 2110 |
| post-storage-service | 497 | 492 | 521 | 496 |
| post-storage-memcached | 117 | 146 | 142 | 127 |
| home-timeline-service | 158 | 0 | 106 | 105 |
| home-timeline-redis | 42 | 1 | 28 | 28 |
| user-timeline-service | 0 | 228 | 84 | 76 |
| user-timeline-redis | 1 | 44 | 17 | 15 |
| user-timeline-mongodb | 4 | 10 | 6 | 6 |
| 合計 (k6 除く) | **2984** | **2982** | 3013 | 2983 |

- **飽和状態では H と U の重さは同じ** (合計 2984 vs 2982 m、nginx は H/U = 1.05)。try4 の「nginx で 4.6 倍」は投稿約 2 万件で U の応答がほぼ空だったためと確定 (応答量も H 5.8 MB/s・U 5.7 MB/s でほぼ同じ)。
- 違いは真ん中の担当だけ: H は home-timeline-service (158 m) + home-timeline-redis、U は user-timeline-service (228 m) + user-timeline-redis。nginx・post-storage は共通。
- 2:1 の足し合わせ 2983 m vs 別の日に測った P3 3013 m (差 −1.0%)。
- ②への意味: H:U の比を変えても、全体と nginx・post-storage の CPU はほとんど変わらない。比で動くのは home-timeline と user-timeline の 2 サービス (と各 redis) だけ。2 軸にまとめたときの弱点は、この 2 サービスに限られる。
- 限界: 各 1 回、400 回/s・1 台のみ。U の後半で memcached の外れが 2,571 件増えた (U で初めて読まれた投稿、CPU への影響は小さいと見るが未確認)。
- 2026-12-07 ユーザ「スケーリング対象のサービスに対して、三つの負荷がかかるか否かを示した表を作ってほしい」→ `load-matrix.csv` (13 サービス × H・U・C、CPU m と o/x)。
