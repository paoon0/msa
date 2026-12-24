# 05-mix-cpu5 の手引き (ドライバとマニフェストが思ったとおりに動いたかを、自分の目で確かめる)

作成 2026-12-23。対象は `scripts/measure-mix-cpu.sh` と、それが呼ぶ `scripts/_write_mixpoint.py`・`scripts/grpc_lb_patch.py`。コードは変更していない。
手本は `../archive-202610/02-mix-cpu2/CHECKLIST.md` (mix-cpu2 版の解説)。mix-cpu5 はその後継で、ドライバが少し変わっている (§6 に違いを書いた)。

**表記の約束**
- 【事実】= ログ・CSV・ファイルを実際に数えたり計算したりして確かめたこと
- 【推測】= 確かめていないこと
- 行番号は、このフォルダの `scripts/` にあるコピーの行番号。ほかのファイルは `ファイル名:行` で示す。
- 「リポジトリ」= `C:\msa`。ログ中の `/home/mizuki/ダウンロード/msa` は実験マシン上の同じ場所。

---

## 0. 先に知っておく用語 (初学者向けの補足)

| 用語 | 一言の説明 |
|---|---|
| Deployment | 「この Pod を何台動かす」と Kubernetes に宣言するもの。台数 (replicas) はここで決まる |
| Pod | コンテナ (サービスのプログラム) を入れる箱。分離構成では 1 Pod に 1 サービス |
| requests (予約枠) | 「この CPU 量は確保してほしい」という予約。HPA が使用率を測るときの分母にもなる (単位 m = ミリコア、1000m = 1 コア) |
| limits (上限) | 「これ以上は使わせない」という上限。超えると CPU を絞られる (スロットリング) |
| HPA | 台数を自動で増減する仕組み。使用率が目標 (ここでは 70%) を超えると台数を増やす。**この 05 では HPA は使わない** (台数固定) |
| Service | Pod 群への固定の宛先 (名前)。通常の Service は「接続」単位で Pod を振り分けるので、gRPC では偏りやすい |
| headless Service | 仲介せず、全 Pod の IP をそのまま返す Service。クライアント側で振り分けるときに使う (名前は `<名前>-hl`) |
| gRPC | サービス間の通信方式。1 本の接続を使い回すので、振り分けが偏りやすい |
| k6 | 負荷をかける道具。「周/秒」で目標レートを決め、遅れても投げ続ける (開ループ) |
| 1 周 | 購入 (b) = 商品を見る→カートに入れる→購入。閲覧 (v) = 商品を見るだけ |
| 点 `b50v150` | 購入 50 周/秒 + 閲覧 150 周/秒 を同時にかける 1 つの配合 |
| Prometheus | CPU 使用量などの計測値を貯めている監視の仕組み。ドライバが問い合わせて値を取る |
| ρ (ロー) | 閲覧 1 周の CPU ÷ 購入 1 周の CPU。CPU = c + β·購入 + ν·閲覧 と当てはめたときの ν/β |

---

## 1. 全体像

**この実験が測るもの**: 分離構成 (1 Pod 1 サービス)・HPA 無し・全サービスを 1 台、または 2 台に固定した状態で、購入と閲覧を混ぜた負荷 17 配合をかけ、各サービスのコンテナが使う CPU (ミリコア) を測る。サイクル 6 回くり返す。これから ρ (サービスごとの閲覧/購入の重さの比) を出す。
mix-cpu4 との違いは **k6 が 20 要求に 1 回だけ接続を閉じる (`CLOSE_EVERY=20`)** ことと、周波数を固定していること (`cpufreq-mix-cpu5-start.txt`)。

```
measure-mix-cpu.sh
 ├ 設定を読む (44–89)                          ← 値は ${変数:-既定値}。実際の値は起動コマンドの環境変数で決まった
 ├ ログへの二重書き出しを始める (91)
 ├ START 行を出す (92)                          ← 条件の記録 (sha 等は無い。§5-3)
 ├ 点の名前の検査 (95–100)
 └ ensure_promq (213) → サイクル 1〜6 (214–239)
     ├ 台数ブロックの順: 奇数サイクル = 1台→2台 / 偶数 = 2台→1台 (216)
     └ 台数ブロック (217–237)
         ├ deploy "$n" (218 → 122–158) … 構成を立て直す
         │    ├ HPA と Deployment を全部消す (124–126)
         │    ├ km2/normal の 10 サービス + redis-cart を apply (127)
         │    ├ 全サービスを n 台に固定 (129)、redis-cart は 1 台 (130)
         │    ├ limits の上書き (131–133)、requests の上書き (134–136 = 空なので何もしない)
         │    ├ gRPC 振り分け: grpc_lb_patch.py → kubectl patch (137–146)
         │    ├ 立ち上がり待ち (147)、台数と枠をログへ (148–149)、30 秒待つ (150)
         │    └ 慣らし負荷 b100 を 180 秒 (151–157、結果は捨てる)
         └ 17 点をランダムな順に (219 の shuf)
              ├ cool_down (164–169) … CPU 温度 70℃ 以下まで待つ
              ├ run_point (172–211)
              │    ├ start_k6 (116–120) … k6 の Job を作る
              │    ├ 窓の時刻を計算 (179–185)、窓の終わり+15 秒まで待つ (186)
              │    ├ Prometheus に 9 本問い合わせ (189–200)
              │    ├ k6 のログから集計を回収 (202–205)
              │    └ _write_mixpoint.py (206–209) → CSV 4 本に追記
              └ rest 60 秒 (220, REST_POINT)
 DONE 行 (241)   解析は別に手で実行 (analysis/)
```

【事実】実際の実行 (`data/results-mix-cpu5.log`) を数えた結果は §5 にある (START 1 回、測定点 204 = 17 点 × 2 台数 × 6 サイクル、deploy 12 回)。

---

## 2. ファイルごとの役割

### 2.1 `scripts/` (3 ファイル)

| ファイル | 何をするか | 誰が呼ぶか |
|---|---|---|
| `measure-mix-cpu.sh` | ドライバ本体。構成を立て、負荷をかけ、Prometheus と k6 から値を集めて CSV に書く | 人が実験マシンで起動 (起動コマンドの原文は `../../../km2/experiments/summer2026/LAUNCH-COMMANDS.md:387`) |
| `_write_mixpoint.py` | 1 点ぶんの値を CSV 4 本 (`results-…csv`、`-series.csv`、`-raw.csv`、`-times.csv`) に追記し、ログに 1 点の要約を出す | `measure-mix-cpu.sh:209` (`python3 "$DIR/_write_mixpoint.py" …`) |
| `grpc_lb_patch.py` | gRPC の振り分け用の `kubectl patch` / `kubectl apply` のコマンド列を**文字として出力するだけ** (自分ではクラスタに触らない) | `measure-mix-cpu.sh:144` (出力を `/tmp/lb-$$.sh` に書き、145 行で `bash` が実行) |

注意 (パス): ドライバは `DIR=$REPO/km2/experiments/rightsizing` (33 行) を基準にして `_write_mixpoint.py` を呼び、`grpc_lb_patch.py` だけは `$REPO/km2/experiments/summer2026/grpc_lb_patch.py` (144 行) を呼ぶ。**このフォルダの `scripts/` に 3 つ並べたのはコピーの都合**で、実験時は 2 つの別フォルダにあった。

### 2.2 `manifests/normal/` (13 ファイル、分離構成のマニフェスト)

ドライバは 127 行で、サービス名 10 個 (37–38 行) + `redis-cart` について `$MANIFEST_DIR/<名前>.yaml` が**あれば** apply する。`redis-cart.yaml` というファイルは無いので (`cartservice.yaml` の中に redis-cart も入っている)、cartservice.yaml の apply で redis-cart も立つ (127 行のコメント)。

| ファイル | 中身 | 呼ばれるか |
|---|---|---|
| `adservice.yaml` | 広告 (Java)。requests 300m / limits 500m | 127 行 |
| `cartservice.yaml` | カート (requests 560m / limits 960m) **と redis-cart** (requests 300m / limits 500m) の 2 つの Deployment。`REDIS_ADDR=redis-cart:6379` | 127 行 |
| `checkoutservice.yaml` | 購入の取りまとめ。requests 800m / limits 1200m。イメージ `mizuki0118/mygo:bunpupaymail`。呼び先 6 つは全部 Service 名 (localhost 無し) | 127 行 |
| `currencyservice.yaml` | 通貨変換。800m / 1600m | 127 行 |
| `emailservice.yaml` | メール。200m / 300m | 127 行 |
| `frontend.yaml` | Web の入口。1000m / 1600m。呼び先 8 つは全部 Service 名。`frontend` (ClusterIP、k6 の宛先) と `frontend-external` (LoadBalancer) の 2 つの Service | 127 行 |
| `paymentservice.yaml` | 支払い。200m / 300m | 127 行 |
| `productcatalogservice.yaml` | 商品カタログ。600m / 1000m | 127 行 |
| `recommendationservice.yaml` | おすすめ。1200m / 1600m。`PRODUCT_CATALOG_SERVICE_ADDR=productcatalogservice:3550` | 127 行 |
| `shippingservice.yaml` | 配送。320m / 560m | 127 行 |
| `kustomization.yaml` | マニフェストをまとめて apply するための目録 (10 サービスを列挙、loadgenerator はコメントアウト) | **呼ばれない** (ドライバは 1 ファイルずつ apply) |
| `loadgenerator.yaml` | 旧式の負荷 (locust) の Job | **呼ばれない** (負荷は k6 に置き換え済み) |

【事実】この 13 ファイルは、`06-pdist-k3-sep3/manifests/normal/`・`07-pdist-k3-pair3/manifests/normal/` と**完全に同じ** (`diff -rq` で差なし)。また 11/20 のコミット `c52e224` 時点の `km2/normal/` の 10 サービスのファイルとも一致 (sha256 比較)。

【事実】`checkoutservice.yaml`・`emailservice.yaml`・`paymentservice.yaml` には `sidecar.istio.io/inject: "true"` と `proxyCPU` の注釈が付いている (他は `"false"`)。しかし Istio は入れていないので効かない。【事実】ログの「枠」行 (§5-7) を見ると、全 Pod のコンテナは 1 つだけ (`checkout:800m/1200m` など。`istio-proxy` が無い) → サイドカーは付いていない。

### 2.3 `k6/` (2 ファイル)

| ファイル | 何をするか | 誰が呼ぶか |
|---|---|---|
| `k6-job.yaml` | k6 を動かす Job の雛形。`__RATE__` (購入レート) `__BROWSE__` (閲覧レート) `__WARM__` `__MEAS__` `__PRE__` `__MAX__` `__NOREUSE__` `__CLOSEEVERY__` を `sed` で埋める | `measure-mix-cpu.sh:119–120` (`start_k6`) |
| `checkout.js` | k6 のシナリオ。購入 1 周 = GET /product → POST /cart → POST /cart/checkout (`:109–134`)、閲覧 1 周 = GET /product (`:137–146`)。到着レート一定 (開ループ)。計測窓だけを数え、取りこぼし (`dropped_win`) と遅延を集計して `@@@K6_BEGIN@@@` 〜 `@@@K6_END@@@` の間に JSON で出す (`:148–192`) | k6 の Job の中 (`k6-job.yaml:26`)。`ConfigMap k6-script` 経由 (`measure-mix-cpu.sh:117`) |

`CLOSE_EVERY` の働き (`checkout.js:36–45`): 各仮想ユーザーが要求 20 回に 1 回だけ `Connection: close` を付けて接続を閉じる。次の要求で張り直すときに Service が Pod を選び直すので、台数を増やしたときに負荷が 1 Pod に偏らない。

### 2.4 `data/` (6 ファイル。生データなので読み取り専用)

| ファイル | 中身 | 書いたもの |
|---|---|---|
| `results-mix-cpu5.log` | 画面出力の全記録 (START 行、各点の要約、「!!」警告) | `measure-mix-cpu.sh:91` の `tee` |
| `results-mix-cpu5.csv` | 主データ。1 行 = 1 点 × 1 コンテナ (同じ Deployment の Pod は合計)。列は `cycle,point,replicas,buy_target,…,deploy,container,pods,usage_mc,req_mc,lim_mc,throttle_pct,throttled_mc,node_cores,freq_ghz,temp_max_c` | `_write_mixpoint.py:84–95` |
| `results-mix-cpu5-raw.csv` | CPU 時間の累計 (秒) の生の記録 (約 15 秒おき、Pod ごと) | `_write_mixpoint.py:102–148` |
| `results-mix-cpu5-series.csv` | 隣り合う 2 記録の差から出した 15 秒前後ごとの CPU [m] | 同上 |
| `results-mix-cpu5-times.csv` | 1 点 1 行。Prometheus に聞いた区間と k6 が実際に数えた窓の時刻、ずれ (`margin_start_s` / `margin_end_s`) | `_write_mixpoint.py:167–198` |
| `cpufreq-mix-cpu5-start.txt` | 起動直前の CPU 周波数設定 (`no_turbo=1`、P コア 2100 MHz 固定、E コア 1500 MHz 固定) | 起動コマンドの前段 (`LAUNCH-COMMANDS.md:387`) |

### 2.5 `analysis/` (解析。実験後に手で実行)

| ファイル | 何をするか | 入力 → 出力 | 誰が呼ぶか |
|---|---|---|---|
| `rho_raw_mc4mc5.py` | mix-cpu4 と mix-cpu5 の CPU を、`-raw.csv` の生カウンタ (窓内の最初と最後の差) から作り直した CSV を書く。Prometheus の `rate()` は窓の端で過小になるため (メモリ `prometheus-rate-edge-underestimate`) | `results-mix-cpu4(5)-raw.csv`+`.csv` → `analysis-rho5-work/mc4raw.csv`・`mc5raw.csv` | 人。`analyze_rho2.py` を読み込んで除外規則を借りる (`:5`) |
| `rho_compare_mc4mc5.py` | `mc4raw`・`mc5raw` から 10 サービスの ρ を 1 台・2 台別に並べ、サイクルブートストラップ 95% 区間と t 区間を出す | `analysis-rho5-work/*.csv` → 標準出力 (= `analysis-rho5.txt`、【推測】リダイレクトで保存) | 人 |
| `check_pod_balance.py` | 台数 2 の点で、Pod ごとの負荷の偏りを確かめる (最大/最小・最小/平均) | `results-mix-cpu5-raw.csv`+`-times.csv` → 標準出力 (= `analysis-podbalance-mc5.txt`、【推測】) | 人 (`results-mix-cpu5` と引数を渡す) |
| `make_linest_xlsx.py` | β・ν・c を Excel の式 (LINEST) だけで再計算できるファイルを作る | `analysis-rho5-work/mc5raw.csv` → `analysis-rho5-linest.xlsx` | 人 (`openpyxl` が必要) |
| `analysis-rho5.txt` | 上記 `rho_compare_mc4mc5.py` の出力 | — | — |
| `analysis-podbalance-mc5.txt` | 上記 `check_pod_balance.py` の出力 | — | — |
| `analysis-rho5-linest.xlsx` | 上の Excel。**中身は開いていない (未確認)** | — | — |
| `analysis-rho5-work/mc4raw.csv`, `mc5raw.csv` | 生カウンタから作り直した CPU の CSV (2448 行ずつ) | — | — |

【事実】`rho_raw_mc4mc5.py:5`・`rho_compare_mc4mc5.py:4`・`make_linest_xlsx.py:3` はどれも **`analyze_rho2.py` を同じフォルダから読む**が、このフォルダの `analysis/` には `analyze_rho2.py` が**無い** (mix-cpu2 用のコピーは `../archive-202610/02-mix-cpu2/analysis/analyze_rho2.py` にある)。さらに `mc4raw.csv` を作るには mix-cpu4 の生データが要るが、それもここには無い。→ **このフォルダの中だけでは解析を再実行できない**。`mc5raw.csv` までは出来上がりが入っている。
`plan/` フォルダは**このフォルダには無い** (mix-cpu5 の計画書は元の場所だけ)。

---

## 3. ドライバがマニフェストを上書きするもの

マニフェストに書かれた値が、実験中は別の値になっているもの。

| # | 何を | マニフェストの値 | 実験中の値 | どの行で |
|---|---|---|---|---|
| ① | **Deployment の台数** | 各 yaml の replicas (1 または未指定) | 全サービス `reps` 台 (1 または 2)、redis-cart は常に 1 | `kubectl scale … --replicas=$reps` (129)、redis (130)。`reps` は 218 行 `deploy "$n"` の `n`。`REPLICAS="1 2"` (45 行) を、216–217 行の順 (奇数サイクル 1→2、偶数 2→1) で回す |
| ② | **HPA** | (この 05 のマニフェストに HPA は無い) | HPA は作らない。念のため全部消す | `kubectl delete hpa --all` (124 と 128) |
| ③ | **limits** (frontend) | 1600m | **3000m** | `kubectl set resources deploy/frontend --limits=cpu=3000m` (131–133)。値は 59 行 `LIMIT_OVERRIDE` |
| ③ | limits (productcatalogservice) | 1000m | **3000m** | 同上 |
| ③ | limits (adservice) | 500m | **1000m** | 同上 |
| ④ | requests (全サービス) | マニフェストのまま | **上書きしない** (`REQUEST_OVERRIDE` は空、64 行) | 134–136 は空のループなので何もしない |
| ⑤ | **gRPC の振り分け** (frontend / checkoutservice / recommendationservice) | 宛先は `<名前>:<ポート>` (通常の Service) | 宛先を `<名前>-hl:<ポート>` (headless) に書き換え、`GRPC_LB_POLICY=round_robin` と `GRPC_RESOLVE_EVERY=30` を追加。**イメージも差し替え**: frontend → `mizuki0118/mygo:frontend-lb`、checkout → `mygo:checkout-lb`、reco → `mygo:reco-lb`、`imagePullPolicy: Always` | `grpc_lb_patch.py:54–99` が作ったコマンドを 145 行で実行。差し替え先は 67–69 行。headless Service の新規作成は `grpc_lb_patch.py:101–106` |
| ⑥ | 慣らし負荷 | (マニフェストに無い) | 台数ブロックの最初に b100 を 180 秒かけて結果を捨てる | 151–157 (`PREWARM`、`PREWARM_POINT`) |
| ⑦ | k6 の接続の張り直し | — | `CLOSE_EVERY=20` | `-e s/__CLOSEEVERY__/$CLOSE_EVERY/` (120) |

**上書きしていないもの** (注意): probe の timeout (reco の readiness/liveness は既定の 1 秒のまま。06/07 では `PROBE_TIMEOUT=5` で 5 秒に緩めているので**条件が違う**)、memory、サイドカー注釈の書き換え (06/07 のドライバ `bundle-vs-loss2.sh:425` には全 Deployment を `inject:"false"` にするパッチがあるが、05 には無い。Istio 自体を入れていないので結果は同じ)。

---

## 4. 自分の目で確かめる方法 (チェックリスト)

ログは `data/results-mix-cpu5.log`、CSV は `data/results-mix-cpu5.csv`。

**A. 条件が設定どおりか**
- [ ] ログ 1 行目 (START 行、`measure-mix-cpu.sh:92` が出力) に、次が書かれている:
  - `no_reuse=0 close_every=20` … 張り直しは 20 要求に 1 回
  - `points=[…]` に 17 個 (`v75 v150 v300 b25 … b100v150`)
  - `replicas=[1 2] cycles=6 warm=60s meas=180s prewarm=180s@b100`
  - `limits=[frontend=3000m productcatalogservice=3000m adservice=1000m]`、`requests=[マニフェスト]`
  - `grpc_lb=1`、`rest=60/0/0s` (点の後 60 秒休む)、`cool=70℃`、`(HPA無し)`
- [ ] START 行に**出ない**もの: SETTLE (30 秒、49 行)、PRE_VUS/MAX_VUS (300/3000、52–53 行)、ファイルの sha、コミット番号。これらはスクリプトの既定値を信じるしかない。
- [ ] `data/cpufreq-mix-cpu5-start.txt` の 1 行目に `no_turbo=1`、各コアの `min = max` (P 2100、E 1500)。

**B. 各ブロックの立ち上げ (deploy)**
- [ ] 各 `---- deploy 分離 (固定N台, HPA無し) ----` の直後に「limits 上書き: frontend cpu=3000m …」が 3 行 (131–133)。
- [ ] 「gRPC負荷分散: checkoutservice (checkout+img)」「frontend (server+img)」「recommendationservice (server+img)」の 3 行 (grpc_lb_patch.py:98 が出す)。この 3 つのイメージが差し替えられた印。
- [ ] 「deploy: adservice=N/N cartservice=N/N … redis-cart=1/1 …」(148 行) で、**redis-cart 以外が全部 N/N** (N = 1 または 2)、redis-cart は常に 1/1。
- [ ] 「枠(req/上限lim): …」(149 行) の requests がマニフェストの値 (adservice 300m、cartservice 560m、checkout 800m、currency 800m、email 200m、frontend 1 (= 1000m)、payment 200m、catalog 600m、reco 1200m、shipping 320m、redis 300m) と一致し、上限が frontend 3、catalog 3、adservice 1 (単位はコア。= 3000m・3000m・1000m)。**この行の書式では 1000m 以上は `1`、`3` のようにコア単位で出る**。
- [ ] 「慣らし負荷 180s (b100, 結果は捨てる)」(153 行)。

**C. 各点 (測定の 1 回)**
- [ ] `==== [cycN][×n台] 点 (buy=… view=… 周/秒) 日時 ====` (174 行)。N と n と点の並びを数える。
- [ ] 「冷却待ち Ns → T℃」(169 行) の T が 70 以下 (開始時の温度)。
- [ ] 「時刻: t_run=… t_beg=… t_end=… Prometheus の区間 …〜… (160s)」(185 行)。
- [ ] 「-> buy 達成/目標 view 達成/目標 周/秒 取りこぼし(窓) …」(`_write_mixpoint.py:154`)。**達成 = 目標**、取りこぼし 0 が正常。
- [ ] 「時刻 (k6 の開始=summary から): k6 の窓は t_beg より … s、Prometheus の区間の余裕 始め … s / 終わり … s」(`_write_mixpoint.py:195`)。余裕が両方プラスなら、Prometheus の区間は k6 の窓の内側に収まっている。「!! 区間が k6 の窓からはみ出した」が出ていない。
- [ ] 点ごとの表 (`_write_mixpoint.py:158`) の Pod 数の列 (Pod) が n (redis-cart は 1)。
- [ ] 「!! summary回収失敗」が 0 件 (その点は CSV に書かれず、欠測になる。205 行)。
- [ ] 「!! 絞り 5% 超 (解析で捨てる): …」(`_write_mixpoint.py:164`)。この印が付いた行は解析で除外される。

**D. CSV で確かめる (`results-mix-cpu5.csv`)**
- [ ] `replicas` 列 = 1 または 2。`pods` 列 = `replicas` (redis-cart と k6load は例外で常に 1)。
- [ ] `req_mc` 列 = マニフェストの requests × `pods` (HPA が requests を書き換えていないことの確認)。
- [ ] `lim_mc` 列: frontend と productcatalogservice が 3000 (× pods)、adservice が 1000 (× pods)。
- [ ] `buy_dropped_win` と `view_dropped_win` が 0 (窓の取りこぼし)。目標 × 180 秒の 1% を超える点は除外される (解析側の規則)。
- [ ] `freq_ghz` が 1.47〜1.80 付近 (固定した P 2.1 / E 1.5 GHz の全コア平均の上限は (8×2.1+8×1.5)/16 = 1.8)、`temp_max_c` が低い。
- [ ] `-times.csv` の `margin_start_s`・`margin_end_s` が全部プラス。

**E. 全体の数え上げ (§5 と同じ数え方)**
```
grep -c 'MEASURE-MIX-CPU START' data/results-mix-cpu5.log      # 1
grep -c '^==== \[cyc' data/results-mix-cpu5.log                # 204
grep -c -- '---- deploy' data/results-mix-cpu5.log             # 12
grep -c 'summary回収失敗' data/results-mix-cpu5.log            # 0
```

---

## 5. 実際に照合した結果

### 5-1. 回数 (ログ `data/results-mix-cpu5.log` の数え上げ)

| 項目 | 計画 (START 行・起動コマンド) | 実際 | 一致 |
|---|---|---|---|
| START 行 | 1 回 | 1 回 (2026-11-20T16:51:04) | 一致 |
| DONE 行 | 1 回 | 1 回 (2026-11-21T12:38:28。所要 19 時間 47 分) | 一致 |
| サイクル | 6 | 6 (`CYCLE 1 / 6` … `6 / 6`、開始は 16:51, 20:09, 23:26, 02:44, 06:02, 09:20 で約 3 時間 17 分おき) | 一致 |
| 台数ブロック (deploy) | 12 (= 6 × 2) | 12 | 一致 |
| 台数ブロックの順番 | 奇数サイクル 1台→2台、偶数 2台→1台 | 1台2台 / 2台1台 / 1台2台 / 2台1台 / 1台2台 / 2台1台 | 一致 |
| 慣らし負荷 | 12 | 12 | 一致 |
| 測定点の開始 (`==== [cyc`) | 204 (= 17 点 × 2 台数 × 6 サイクル) | 204。サイクル × 台数ごとに 17 点ずつ、同じ組の重複なし | 一致 |
| `data/results-mix-cpu5.csv` の点の数 | 204 | 204 点 (2448 行 = 204 × 12 コンテナ行)、`-times.csv` は 204 行 | 一致 |
| summary 回収失敗 | 0 | 0 | 一致 (起動記録 `LAUNCH-COMMANDS.md:390` の「204 点すべて回収」とも一致) |
| 「冷却待ちが上限に達した」 | — | 0 回。冷却待ちの最長は 1 秒、開始時の温度の最高は 48℃ (= 毎回 70℃ 以下で始めた) | — |

### 5-2. ログに sha (ファイルの指紋) があるか

【事実】**無い。** 05 の START 行 (`measure-mix-cpu.sh:92`) には `commit=` も `sha256[…]` も出ない (この機能は 06/07 のドライバで追加された)。したがって「コピーが実験時の版と同じか」は**ログからは確かめられない**。代わりに次を確かめた:

| ファイル | コピーの sha256 先頭 12 桁 | 2026-11-22 のコミット `331cb2f` の同じファイル | 照合 |
|---|---|---|---|
| `scripts/measure-mix-cpu.sh` | `8db73715ab4c` | `8db73715ab4c` | 一致 |
| `scripts/_write_mixpoint.py` | `a1e6a1ec2e5f` | `a1e6a1ec2e5f` | 一致 |
| `scripts/grpc_lb_patch.py` | `ae46513e10c0` | `ae46513e10c0` | 一致 |
| `k6/checkout.js` | `b4c48d3f2503` | `b4c48d3f2503` | 一致 |
| `k6/k6-job.yaml` | `28b0a18ad4ad` | `28b0a18ad4ad` | 一致 (ただし下の注) |

**注 1 (重要)**: 一致したのは「実験の 1 日後のコミット `331cb2f` と同じ」という意味で、**実験時 (11/20 16:51) の版と同じという証拠ではない**。mix-cpu5 は `331cb2f` より前の未コミット状態で走った (ドライバは `c52e224` + 未コミットの CLOSE_EVERY 追加。`LAUNCH-COMMANDS.md:384`)。
**注 2 (k6-job.yaml の食い違い)**: コピーの `k6-job.yaml:25` は `grafana/k6@sha256:3d8e5c7f…` と digest で固定されているが、これは 11/21 に固定した版。`331cb2f` の 1 つ前のコミットでは `grafana/k6:latest` だった。実験時は **`latest` 指定**で、実際に動いた k6 の中身は起動時にユーザが Pod の中で確認した (v2.4.0、同じ digest。`LAUNCH-COMMANDS.md:384`)。つまり「ファイルの写しは固定版だが、実験中の指定は latest で、結果的に同じ digest だった」。
**注 3**: `checkout.js` の `CLOSE_EVERY` 機能 (36–45 行) は 11/22 のコミットで初めて入った (その前の版には無い)。実験は未コミットのこの版で走ったと解釈できるが、バイト単位の一致は確かめられない。

### 5-3. 枠 (requests) — 05 は「マニフェストのまま」のはず

【事実】
- START 行: `requests=[マニフェスト]`。
- ログの「枠(req/上限lim)」行 12 本は**すべて同じ内容**: `adservice 300m/1`、`cartservice 560m/960m`、`checkoutservice 800m/1200m`、`currencyservice 800m/1600m`、`emailservice 200m/300m`、`frontend 1/3`、`paymentservice 200m/300m`、`productcatalogservice 600m/3`、`recommendationservice 1200m/1600m`、`redis-cart 300m/500m`、`shippingservice 320m/560m` (`1`・`3` はコア単位)。requests は `manifests/normal/*.yaml` の値と一致、limits は frontend 3、catalog 3、ad 1 だけが上書き値 (§3 ③)。
- CSV (`results-mix-cpu5.csv`) の `req_mc` 列を、マニフェストの requests × 台数 と全行突き合わせ: **2448 行のうち k6load の行を除く全行で不一致 0**。`pods` 列も台数と**不一致 0** (redis-cart は常に 1)。
- `lim_mc` 列: 1 台のとき frontend 3000・catalog 3000・ad 1000、2 台のとき 6000・6000・2000 (倍) を確認。

### 5-4. 負荷と窓

【事実】
- 取りこぼし (窓): 目標 × 180 秒の 1% を超えた点が **4 点** (すべて 1 台ブロック): cyc1 b100v150 (1.06%)、cyc3 b100v150 (1.11%)、cyc4 b100v150 (1.33%)、cyc5 b50v300 (1.34%)。最大 1.34%。解析側の規則で除外されるか、飽和点として別扱い (`analysis-rho5.txt` の「飽和 2 点を外した ρ」= b100v150・b50v300)。
- 絞り (スロットリング) 5% 超の警告: **5 回**、すべて 1 台ブロックの `b100v150` の emailservice (7.4%、5.8%、10.0%、8.1%、8.3%)。cyc4 には出ていない。この行は解析で捨てられる。
- `-times.csv`: 204 行、`k6_start_src` はすべて `summary`、`margin_start_s` の最小 9.9 秒・`margin_end_s` の最小 7.7 秒で**負の値なし**。つまり Prometheus の区間 (160 秒) は全点で k6 の計測窓の内側に収まっている。
- 周波数 (`freq_ghz`) は 1.468〜1.800 GHz、温度の最大は 55℃ (`temp_max_c`)。

### 5-5. gRPC の振り分けと limits

【事実】deploy 12 回すべてで、「limits 上書き」3 行、「gRPC負荷分散: checkoutservice / frontend / recommendationservice」3 行が出ている (12 回 × 各 1)。deploy 後の台数行は 1 台ブロックで全 11 Deployment が 1/1、2 台ブロックで redis-cart 以外が 2/2 (各 6 回)。
【事実】Pod 間の偏り (`analysis/analysis-podbalance-mc5.txt`): 台数 2 以上の 837 点、Pod 数が台数と合わない点 0、負荷の乗らない Pod (最小/平均 < 0.5) は全サービスで 0 件。→ CLOSE_EVERY=20 と headless 振り分けは働いている (この解析ファイルの数字を読んだだけで、再計算はしていない)。

---

## 6. 気になる点

1. **ログに sha が無く、コピーが実験時の版と同じか確かめられない** (§5-2)。コミット `331cb2f` と一致するだけ。
2. **`k6-job.yaml` のコピーは digest 固定版だが、実験時は `latest` 指定** (§5-2 注 2)。結果の再現性は「同じ digest だった」という起動時の確認 (`LAUNCH-COMMANDS.md:384`) だけが根拠。
3. **解析スクリプトがこのフォルダだけでは動かない**: `analyze_rho2.py` と mix-cpu4 の生データが無い (§2.5)。xlsx の中身は未確認。
4. **START 行が一部の設定を出さない**: SETTLE (30 秒)、PRE_VUS/MAX_VUS (300/3000) は既定値頼み。
5. **起動コマンドの原文はログに無い**。`LAUNCH-COMMANDS.md:387` の記録が根拠。
6. 取りこぼし 1% 超の点が 4 点、email の絞り 5% 超が 5 回ある (すべて 1 台ブロックの高負荷点)。解析の規則どおりに除外される前提だが、**除外後の点数は本手引きでは再計算していない**。
7. ログの `枠(req/上限lim)` の書式は 1000m 以上を `1`、`3` のようにコア単位で出す (500m は `500m`)。`frontend=server:1/3` を「requests 1m / limits 3m」と読み違えないこと。
8. `measure-mix-cpu.sh` の 110–114 行の `promr` は定義されているが呼ばれていない (旧版の名残。【推測】)。

## 7. 確認できなかったこと
- 実験時 (11/20 16:51) のスクリプトの中身そのもの (未コミットだった)
- `analysis-rho5-linest.xlsx` の中身
- `analysis-rho5.txt`・`analysis-podbalance-mc5.txt` を作ったコマンド (リダイレクトした、は【推測】)
- 取りこぼし・絞りで除外された後の点の数
