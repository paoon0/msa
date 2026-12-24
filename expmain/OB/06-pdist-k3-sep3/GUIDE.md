# 06-pdist-k3-sep3 の手引き (ドライバとマニフェストが思ったとおりに動いたかを、自分の目で確かめる)

作成 2026-12-23。対象は `scripts/bundle-vs-loss2.sh` (700 行) と、それが呼ぶ補助スクリプト。コードは変更していない。
手本は `../archive-202610/02-mix-cpu2/CHECKLIST.md`。このフォルダは pdist-k3 の**分離 (基準)**。同居の側は `../07-pdist-k3-pair3/` (ドライバは同じ。07 の手引きにも同じ内容を書いてある)。

**表記の約束**
- 【事実】= ログ・CSV・ファイルを実際に数えたり計算したりして確かめたこと
- 【推測】= 確かめていないこと
- 行番号は、このフォルダの `scripts/` にあるコピーの行番号。ほかのファイルは `ファイル名:行`。
- 「リポジトリ」= `C:\msa`。ログ中の `/home/mizuki/ダウンロード/msa` は実験マシン上の同じ場所。

---

## 0. 先に知っておく用語 (初学者向けの補足)

| 用語 | 一言の説明 |
|---|---|
| Deployment | 「この Pod を何台動かす」と Kubernetes に宣言するもの。台数 (replicas) はここで決まる |
| Pod | コンテナ (サービスのプログラム) を入れる箱。分離 = 1 Pod 1 サービス、同居 = 1 Pod に 2〜3 サービス |
| requests (予約枠) | 「この CPU 量は確保してほしい」という予約。HPA が使用率を測る分母でもある (m = ミリコア、1000m = 1 コア) |
| limits (上限) | これ以上は使わせない上限。超えると CPU を絞られる (スロットリング) |
| HPA | 使用率が目標 (ここでは 70%) を超えると台数を自動で増やし、下回ると減らす仕組み |
| ContainerResource | HPA の測り方の 1 つ。Pod 全体の平均ではなく、**コンテナごと**に「自分の requests に対する使用率」を見る。1 Pod に複数コンテナがあれば、一番高いものに合わせて台数を決める |
| 安定化窓 (stabilization window) | HPA が台数を変える前に様子を見る秒数。増やす側 30 秒・減らす側 30 秒に設定 |
| Service / Endpoints | Service = Pod 群への固定の宛先 (名前)。Endpoints = その Service が今振り分け先としている Pod の一覧。Ready でない Pod は一覧から外れる |
| headless Service (`-hl`) | 仲介せず全 Pod の IP を返す Service。クライアント側で振り分けるために使う |
| readiness probe | 「この Pod は仕事を受けてよいか」を調べる定期検査。失敗すると NotReady になり Endpoints から外れる (timeoutSeconds = 応答を待つ秒数、既定 1 秒) |
| Pending / FailedScheduling | Pod をノード (マシン) に置けず待たされている状態 / その出来事。CPU の予約が足りないときなどに起きる |
| k6 | 負荷をかける道具。「周/秒」の到着レートを守る (開ループ) |
| 点 `b50v150` | 購入 50 周/秒 + 閲覧 150 周/秒。1 周は購入 = 商品→カート→購入、閲覧 = 商品を見るだけ |
| 引きずり | 同居 Pod の片方が、相方の需要のせいで、分離のときより多い台数に増えること |
| t_rel | k6 の Pod が Running になった時刻 (t_run) からの秒数。ウォームアップ 0–300 秒、計測窓 300–600 秒、解析の区間 310–590 秒 |

---

## 1. 全体像

**この実験が測るもの**: 分離構成 (normal、1 Pod 1 サービス) を HPA 付きで動かし、5 つの配合 (b100v0 / b50v150 / b50v300 / b75v200 / b0v300) の負荷をかけて、**各サービスが何台に落ち着くか (台数)** と、確保した CPU 枠・使った CPU を測る。12 サイクルくり返す。これが 07 の同居の結果と比べるときの**基準**になる (同居 Pod の台数が、分離の台数より多ければ「引きずられた」)。
各点は「全サービス 1 台に戻す → HPA 無しで Ready を待つ → k6 開始と同時に HPA を作る」の順で、毎回同じ状態から始める。

### 1.1 ドライバの処理の流れ (行番号は `scripts/bundle-vs-loss2.sh`)

```
bundle-vs-loss2.sh
 ├ 設定を読む (34–158)                     値は ${変数:-既定値}。実際の値は起動コマンドの環境変数 (LAUNCH-COMMANDS.md:431)
 ├ ログへ二重書き出し (160)                  tee -a "$LOG"
 ├ 周波数が固定でなければ起動しない (161–168) + cpufreq.sh status を保存 (166)
 ├ FILE_SHA (169–171) → START 行 (172) → 「点ごとリセット」行 (173)
 ├ 設定の検査 (182–197)、出力ファイルの見出し (199–217)
 ├ 関数の定義 (219–510)
 └ メインループ (676–700)
     for サイクル c (677)
       [ROTATE_ARMS=1] アームの順を回転 (679–680)
       for アーム (681)
         deploy "$arm" (682 → 413–502)
            ├ HPA と Deployment を全部消す (419–421)
            ├ apply_arm (422 → 240–329)  … アームのマニフェストを apply
            ├ 全 Deployment を PRESCALE=2 台に、サイドカー注釈を "false" にパッチ (424–428)
            ├ RIGHTSIZE=1: apply_rightsize.py で requests と limits を置換 (436–446)
            ├ GRPC_LB=1: grpc_lb_patch.py で振り分けを入れる (447–454)
            ├ PROBE_TIMEOUT=5: reco の probe を緩める (455–482)
            ├ 立ち上がり待ち (483–484)、「枠(req/上限lim)」をログへ (485)、枠検査 (486)
            ├ 「HPAは作らない」(487) ← 各点で作る
            └ 全台 Ready を待つ (489–501)、台数をログへ (501)
         sleep 10 (683)
         点×開始台数の順 (685、order_points 370–378)
         for 点 (686)
            ├ cool_down (688、110–115)        CPU 温度 70℃ 以下まで待つ
            ├ reset_point (689、345–367)
            │    ├ HPA 全削除 (347)、枠検査 (348、check_frames 333–341)
            │    ├ 全 Deployment を開始台数 (STARTS=1) に scale、redis-cart は 1 (349–352)
            │    └ 全台 Ready と旧 Pod の消滅を待つ (353–364)、gRPC 引き直し待ち 35 秒 (365–366)
            └ run_rate (690、513–674)
                 ├ k6 Job を作る (517–520)、直後に HPA を作る make_hpa (523、384–411)
                 ├ k6 Pod が Running になるのを待つ (527–528)、実際のイメージの照合 (531–533)
                 ├ 15 秒ごとの時系列採取を裏で開始 (536–538、sample_once 507–510)
                 ├ WARM=300 秒待つ → 窓の始めの台数を記録 (541–542)、イベントの早取り (547–549)
                 ├ MEAS=300 秒待つ (550)、時系列採取を止める (556)
                 ├ 予約枠を Pod の実体から数える reserved.py (557–561)
                 ├ Prometheus へ問い合わせ (569–585)、窓の終わり +25 秒まで待つ (586–588)
                 ├ 予約枠の時間積分 window_reserved.py (593)、開始台数の検査 start_ok.py (600)
                 ├ イベント回収 (607–615)、周波数の再確認 (616)
                 ├ k6 のログから集計を回収 (619–623)
                 ├ _write_extras.py → -times.csv と -raw.csv (625–627)
                 └ results CSV に 1 行 (631–672)
       休憩 REST_ARM (695)、REST_CYCLE (697)  ← どちらも未指定 (0)
 DONE 行 (700)   解析は別に手で実行 (analysis/)
```

### 1.2 `scripts/` (10 ファイル) の役割

| ファイル | 何をするか | 誰が呼ぶか |
|---|---|---|
| `bundle-vs-loss2.sh` | ドライバ本体 | 人が実験マシンで起動 (原文は `../../../km2/experiments/summer2026/LAUNCH-COMMANDS.md:431`) |
| `apply_rightsize.py` | 枠の表 (`plan/rightsize-pdist-k3-mc5.csv`) を読み、各コンテナの requests (と limits の上書き) を `kubectl set resources` のコマンド列として**出力する**。`CHECK=1` のときは実行せず、いまの値が表どおりかを検査して不一致を列挙 (終了コード 1) | `:442` (置換)、`:335` (検査 `check_frames`) |
| `grpc_lb_patch.py` | gRPC の振り分け (宛先を `-hl` に、`GRPC_LB_POLICY=round_robin`、呼び出し側のイメージ差し替え) の kubectl コマンド列を**出力するだけ** | `:452` (出力を `/tmp/lb-$$.sh` に書き `:453` で実行) |
| `sample_hpa.py` | `kubectl get hpa,deploy,pods` の JSON から、コンテナごとに 1 行 (HPA が見た使用率・現在/希望/Ready 台数・Pending 数) を timeline CSV に追記 | `:509` (`sample_once`、15 秒ごとに裏で) |
| `reserved.py` | 今確保されている CPU 枠を Pod の実体から数える (Running と Pending を分ける) | `:557` |
| `window_reserved.py` | 計測区間に確保していた CPU 枠の時間積分 (コア秒) と平均 | `:593` |
| `start_ok.py` | 開始 15 秒以内に全 Deployment が開始台数だったかを timeline から判定 (1 = 一致) | `:600` |
| `collect_events.py` | `SuccessfulRescale` (台数変更) と `FailedScheduling` (載らない Pod) のイベントを CSV 形式にする。API サーバがイベントを 5 分で消すので、窓の始めに裏で取った分と重ねる | `:608`、`:612` |
| `_write_extras.py` | -times.csv (時刻の表と周波数・温度) と -raw.csv (CPU カウンタの生の記録) を書く。k6 集計が取れなかった点でも書く | `:627` |
| `extract_redis.py` | `cartservice.yaml` から redis-cart だけを取り出す | `:263`、`:318`。**この実験のアームでは呼ばれない** (`frontrecocartcatalog`・`mega` アーム専用) |

---

## 2. ファイルごとの役割 (続き)

### 2.2 `manifests/normal/` (13 ファイル、分離のマニフェスト)

`normal` アームは `apply_arm` の `normal|normal2)` (`:243–245`) が、10 サービスの `<名前>.yaml` を 1 つずつ `kubectl apply` する。`cartservice.yaml` の中に redis-cart も入っているので、redis-cart も一緒に立つ。

| ファイル | 中身 (マニフェストの値) | 呼ばれるか |
|---|---|---|
| `adservice.yaml` | 広告 (Java)。requests 300m / limits 500m | `:243–245` |
| `cartservice.yaml` | cartservice (560m / 960m、`REDIS_ADDR=redis-cart:6379`) と **redis-cart** (300m / 500m) の 2 Deployment | `:243–245` |
| `checkoutservice.yaml` | 購入の取りまとめ。800m / 1200m、イメージ `mizuki0118/mygo:bunpupaymail`、呼び先 6 つは全部 Service 名 | 同上 |
| `currencyservice.yaml` | 通貨。800m / 1600m | 同上 |
| `emailservice.yaml` | メール。200m / 300m | 同上 |
| `frontend.yaml` | Web の入口。1000m / 1600m、呼び先 8 つは全部 Service 名。Service `frontend` (k6 の宛先) と `frontend-external` (LoadBalancer) | 同上 |
| `paymentservice.yaml` | 支払い。200m / 300m | 同上 |
| `productcatalogservice.yaml` | 商品カタログ。600m / 1000m | 同上 |
| `recommendationservice.yaml` | おすすめ。1200m / 1600m | 同上 |
| `shippingservice.yaml` | 配送。320m / 560m | 同上 |
| `kustomization.yaml` | まとめて apply するための目録 | **呼ばれない** |
| `loadgenerator.yaml` | 旧式 (locust) の負荷 Job | **呼ばれない** (k6 に置き換え済み) |

【事実】`checkoutservice.yaml`・`emailservice.yaml`・`paymentservice.yaml` には `sidecar.istio.io/inject: "true"` の注釈があるが、ドライバが全 Deployment を `"false"` にパッチする (`:425`)。Istio 自体も入れていない。
【事実】この 13 ファイルは `../05-mix-cpu5/manifests/normal/`・`../07-pdist-k3-pair3/manifests/normal/` と完全に同一 (`diff -rq`)。また 11/22 のコミット `88db95f` の `km2/normal/` のファイルとも一致 (sha256)。

### 2.3 `k6/` (2 ファイル)

| ファイル | 何をするか | 誰が呼ぶか |
|---|---|---|
| `k6-job.yaml` | k6 の Job の雛形。`__RATE__` `__BROWSE__` `__WARM__` `__MEAS__` `__PRE__` `__MAX__` `__NOREUSE__` `__CLOSEEVERY__` を sed で埋める。イメージは digest 固定 (`:25`、`grafana/k6@sha256:3d8e5c7f…`) | `:520` |
| `checkout.js` | 購入・閲覧の 2 シナリオを開ループで流し、計測窓の開始数・遅延・取りこぼし (`dropped_win`) を `@@@K6_BEGIN@@@…@@@K6_END@@@` の間に JSON で出す。`CLOSE_EVERY` (`:36–45`) = 20 要求に 1 回接続を閉じる | k6 の Job 内。ConfigMap `k6-script` 経由 (`bundle-vs-loss2.sh:517`) |

### 2.4 `plan/` (3 ファイル)

| ファイル | 内容 | 誰が呼ぶか |
|---|---|---|
| `rightsize-pdist-k3-mc5.csv` | **枠の表** (deploy, container, request_m の 11 行)。frontend 910、checkout 155、cart 230、catalog 539、currency 367、payment 38、shipping 61、email 53、reco 586、ad 800、redis-cart 300 | `apply_rightsize.py:87–88` が `RSTABLE` として読む (`bundle-vs-loss2.sh:67`、起動コマンドで `rightsize-pdist-k3-mc5.csv` を指定) |
| `make_rightsize_k3.py` | この表の作り方: r = D1 (b50v150・1 台の CPU の 6 サイクル平均) ÷ 1.5。ad=800・redis-cart=300 は決め打ち | 人 (表を作った時だけ。ドライバは呼ばない) |
| `plan-pdist-k3.md` | 計画書。**注意: 本文 §1–§6 は 2 回目までの設計 (WARM 180・MEAS 240、開始 3・4 台、3 配合)**。3 回目の実際の設計は末尾の「追記 6」(5 配合、WARM/MEAS 300/300、開始 1 台、SU/SD 30/30) | 人が読む |

### 2.5 `data/` (10 ファイル。生データなので読み取り専用)

| ファイル | 中身 | 書いたもの |
|---|---|---|
| `pdistk3sep3.log` | 画面出力の全記録 (START 行、各点の要約、「!!」警告) | `:160` の tee |
| `stdout-pdistk3sep3.txt` | 起動コマンドのリダイレクト先。**ログと中身が完全に同じ** (cmp で確認) | 起動コマンド `> stdout-…txt 2>&1` |
| `results-pdistk3sep3.csv` | 主データ。1 行 = 1 点 (60 行、45 列) | `:631–658` |
| `results-pdistk3sep3-times.csv` | 時刻の表 (Prometheus の区間と k6 の窓、余裕 `margin_*`、周波数・温度) | `_write_extras.py` |
| `results-pdistk3sep3-raw.csv` | CPU 時間の累計の生の記録 (Pod ごと) | `_write_extras.py` |
| `timeline-pdistk3sep3.csv` | 15 秒ごとの時系列。コンテナごとの `hpa_util_pct`、`current/desired/ready_replicas`、`pending_pods` | `sample_hpa.py` |
| `events-pdistk3sep3.csv` | 台数変更 (SuccessfulRescale) と載らない Pod (FailedScheduling) のイベント | `collect_events.py` |
| `cpufreq-pdistk3sep3-start.txt` | 起動コマンドの前段で保存した周波数設定 | `cpufreq.sh status >` (人の起動コマンド) |
| `pdistk3sep3-cpufreq-start.txt` | 同じものをドライバが起動直後に保存 (`:166`)。上の 2 つは `now_MHz` 列 (その瞬間の周波数) だけ違う | ドライバ |

### 2.6 `analysis/` (解析。実験後に手で実行。06 と 07 は同じ内容)

| ファイル | 何をするか | 出力 |
|---|---|---|
| `analyze_pdist_k3.py` | 主判定。同居 Pod の台数 (窓内の最頻値) と、分離 12 回の最頻値を比べ、引きずり・損・各種の印を出す | `analysis-pdistk3-3.txt` |
| `detail_pdist_k3.py` | 組 × 配合 × サイクルごとの詳細表 | `detail-pdistk3-3.csv/.md` |
| `loss_tavg_pdist_k3.py` | 損を「窓の時間平均の台数」で数える | `analysis-pdistk3-3-tavg.txt`、`loss-tavg-pdistk3-3.csv` |
| `tavg_replicas_pdist_k3.py` | 台数の時間平均 | `tavg-replicas-pdistk3-3.txt/.csv`、`loss-table-pdistk3-3.csv` |
| `sep_cycles_pdist_k3.py` | 分離 12 サイクルを 1 回ずつ並べ、最頻値に近いサイクルを選ぶ | `sep-cycles-pdistk3-3.csv/.md` |
| `present_pdist_k3.py` | プレゼン用に、分離 c3 と同居の全回を 1 つの CSV に | `present-pdistk3-3.csv` |
| `slide-table-pdistk3-3.md/.csv` | スライド用の表 (ρ の差・affinity・引きずり)。**作るスクリプトは無い (手で写した表、【推測】)**。出所は表の下に書かれている | — |

【事実】`analyze_pdist_k3.py:37–38, 94, 98` は `../summer2026/` から結果を読み、`:86` は枠の表を `analysis/` の中から読む。ほかの 5 本は `/home/mizuki/ダウンロード/msa/km2/experiments/summer2026/` の絶対パス。**このフォルダのままでは動かない** (パスが元の場所前提)。出力 (`analysis-*.txt` など) は入っている。

---

## 3. ドライバがマニフェストを上書きするもの

マニフェストに書かれた値が、実験中は別の値になっているもの。値は START 行と起動コマンドから。

| # | 何を | マニフェストの値 | 実験中の値 | どの行で |
|---|---|---|---|---|
| ① | **requests** (全 10 サービスのコンテナ) | 例: frontend 1000m、checkout 800m、reco 1200m | **枠の表の値**: frontend 910、checkout 155、cart 230、catalog 539、currency 367、payment 38、shipping 61、email 53、reco 586、ad 800 (m)。倍率 `RS_SCALE=1` | `apply_rightsize.py` を `:440–445` で実行 (`:157–158` が `kubectl set resources --containers=<コンテナ> --requests=cpu=…` を出力)。`RS_SERVICES` = 10 サービス、`RS_STRICT=1` (表に無いコンテナがあればアームを中止、`:443–444`)。同居 Pod のコンテナは名前から対応するサービスの値を引く (`apply_rightsize.py:72–84` の `CONTAINER_TO_SERVICE`)。redis-cart は対象外 (マニフェストの 300m のまま。表の 300 と同値) |
| ② | **limits** (frontend / productcatalogservice / adservice だけ) | 1600m / 1000m / 500m | **3000m / 3000m / 1000m** (`LIMIT_OVERRIDE`)。他のコンテナの limits はマニフェストのまま | requests と同じコマンドの `--limits` (`apply_rightsize.py:153–156`、ad は requests 800m > 元の limits 500m で API に拒否されるため) と、置換後の念押し (`:119–121`) |
| ③ | **台数** | 各 yaml の replicas | (a) アームを立てた直後は全 Deployment 2 台 (`PRESCALE`、`:424–428`)。(b) **各点の開始前に全 Deployment を 1 台に戻す** (`STARTS="1"`、`:349–352`)。redis-cart は常に 1 台 | START 行の「開始2台」は (a) の値で、点ごとの開始台数ではない (§6) |
| ④ | **HPA** | (分離のマニフェストに HPA は無い) | `make_hpa` が各 Deployment (redis-cart 以外の全部) に HPA を作る: **ContainerResource の cpu、コンテナごとに平均使用率 70%**、最小 1・**最大 12 台**、増やす側 30 秒・減らす側 30 秒の安定化窓。**k6 を始めた直後**に作る。点の前には全部消す | `:384–411` (作る)、`:523` (点で作る)、`:347`・`:419`・`:423` (消す)。`HPA_MIN/MAX/TARGET`・`SU_WIN/SD_WIN` は起動コマンドの環境変数 |
| ⑤ | **gRPC の振り分け** | 宛先は `<名前>:<ポート>` | 宛先を `<名前>-hl:<targetPort>` (headless Service を新規作成) に書き換え、`GRPC_LB_POLICY=round_robin`・`GRPC_RESOLVE_EVERY=30` を追加。呼び出し側 3 つのイメージを差し替え: frontend → `mizuki0118/mygo:frontend-lb`、checkout → `mygo:checkout-lb`、reco → `mygo:reco-lb`、`imagePullPolicy: Always`。`localhost` 宛て (同居) は触らない | `:447–454` → `grpc_lb_patch.py:54–106` (差し替え先 `:87–89`) |
| ⑥ | **reco の probe の timeout** | 既定 1 秒 (未指定) | readiness・liveness とも **5 秒** (`PROBE_TIMEOUT=5`)。対象は reco のコンテナだけ (イメージ名で探す)。当てたあと読み返し、違えばアームを中止 | `:455–482` |
| ⑦ | **サイドカー注釈** | checkout / email / payment は `"true"` | 全 Deployment を **`"false"`** に | `:425` |
| ⑧ | **k6 の設定** | (k6 のマニフェスト) | `WARM=300`、`MEAS=300`、`PRE_VUS=600`、`MAX_VUS=4000`、`CLOSE_EVERY=20`、購入・閲覧レートは点の名前 (`b50v150` → 50 と 150) から | `:520` の sed。点の分解は `parse_point` (`:176–180`)、k6 のイメージは `k6-job.yaml:25` の digest |
| ⑨ | **冷却待ち** | — | 各点の前に CPU 温度 70℃ 以下まで待つ (最長 600 秒) | `:688`、`:110–115` |

**上書きしていないもの**: memory の requests/limits、probe の period、reco 以外のコンテナの probe、redis-cart の枠。

---

## 4. 自分の目で確かめる方法 (チェックリスト)

ログを `LOG`、CSV を `results-….csv` と呼ぶ。数の期待値は §5 に。

**A. START 行 (ログの 1 行目、`:172` が出力) と 2 行目 (`:173`)**
- [ ] `arms=[…]` が計画どおり
- [ ] `cycles=` が計画どおり
- [ ] `HPA=70%/1-12台`、`warm=300s meas=300s`、`sample=15s`、`様子見=増30s/減30s` (HPA の安定化窓)
- [ ] `rightsize=1 limit_x=0 grpc_lb=1 no_reuse=0 close_every=20`
- [ ] `k6=sha256:3d8e5c7f1d53ec59408c2ffbd9943602a0985ffcbd4a2430ec00f3ffca89796e` (固定した k6)
- [ ] `probe_timeout=5`、`vus=600/4000`、`no_turbo=1` (周波数固定)
- [ ] `commit=…` と `sha256[driver=… checkout.js=… k6-job=… apply_rightsize=… rstable=…]`。**このフォルダのコピーで `sha256sum` して先頭 12 桁を比べる** (§5-3)
- [ ] 2 行目: `points=[…5 配合…] starts=[1] shuffle=1(seed 1) settle=35s rs_strict=1 check_frames=1 limit_override=[frontend=3000m productcatalogservice=3000m adservice=1000m] rs_services=[…10 サービス…] cool=70℃`
- [ ] START 行の `rates=[200 260]` と `browse=0周/s` と `開始2台` は**この実験では使われない値** (表示だけ。§6)。見て「負荷は 200/260 だった」と読まない

**B. アームを立てるとき (`---- deploy <アーム> …` から次の `----` まで)**
- [ ] 「枠を適正化テーブルで置換: …/rightsize-pdist-k3-mc5.csv (対象: 10 サービス, 倍率 req×1 lim×0)」(`:437`)
- [ ] 「limits をコンテナ単位で上書き: frontend=3000m productcatalogservice=3000m adservice=1000m」(`:439`)
- [ ] 「gRPC負荷分散: …」の行 (呼び出し側のコンテナ名とイメージ差し替えの印 `+img`、`grpc_lb_patch.py:98`)
- [ ] 「プローブ緩和: <Deployment>/<コンテナ> timeoutSeconds=5 (読み返し readiness/liveness=5/5)」(`:477`)。「!! プローブの読み返しが違う」が無い
- [ ] 「枠(req/上限lim): …」(`:485`) の requests が枠の表と同じ。**上限は 1000m 以上がコア単位 (`1`、`3`) で出る**
- [ ] 「枠検査 OK: 全コンテナの requests が表どおり (limits 上書き=[…], requests<=limits)」(`:341`)。「!! 枠不一致」が無い
- [ ] 「HPAは作らない (RESET_EACH_POINT=1: 各点で k6 開始の直後に作る)」(`:487`)
- [ ] 見出しの「(HPA 70% コンテナ別, 1-12台, 枠は変更しない)」(`:417`) の**「枠は変更しない」は固定の文言**で、実際は枠を置換している (§6)

**C. 各点 (`---- 点のリセット` から次の点まで)**
- [ ] 「冷却待ち Ns → T℃」(`:115`) の T ≦ 70
- [ ] 「---- 点のリセット [アーム][点] 開始1台」→「枠検査 OK」→「リセット完了 (全台Ready待ち Ns)。gRPC 引き直し待ち 35s: <全 Deployment が 1/1>」(`:365`)。**全部 1/1** (redis-cart も)
- [ ] 「==== [cycN][アーム] 購入=…周/秒 閲覧=…周/秒 点=… 開始1台」(`:514`)
- [ ] 「HPA作成: k6 Job の apply 直後から N 秒で完了」(`:524`、数秒)
- [ ] 「k6 イメージ: pod=… imageID=…@sha256:3d8e5c7f…」(`:532`) が START 行の digest と同じ。違えば「!! k6 のイメージが … 一致しない」(`:533`) が出る
- [ ] 「時刻: t_run=… 窓 …〜… Prometheus の区間 …〜… (280s)」(`:572`)
- [ ] 「載らない Pod (FailedScheduling): 0 件」(`:615`)。件数があれば「!! 載らない Pod …」(`:614`)
- [ ] 「-> 捌けた=…/… 取りこぼし(窓)=0 (全体N)」(`:659`)。**窓の取りこぼしが 0** (「全体」はウォームアップ込みで参考値)
- [ ] 「台数: …」と「動作中の枠 / Pending」。「!! 計測窓の中で台数が変わった」は HPA が窓の中でも動いた印 (異常ではないが、解析の「揺れ」に使う)
- [ ] 「!! start_ok=…」(`:601`) が出ていない (= 開始 15 秒以内の台数が 1 台だった)
- [ ] 「!! 生の記録: 記録が 2 つ未満の Pod N 個」(`_write_extras.py`) = 計測区間の記録が 2 つ未満の Pod があった (途中で作られた・消えた Pod)。どの点かは前の `====` 行で分かる
- [ ] 「!! この点の終わりで周波数が固定されていない」(`:616`) が出ていない

**D. CSV で確かめる**
- [ ] `results-….csv`: `start_ok` 列 = 1、`frames_ok` 列 = 1、`start_replicas` 列 = 1、`dropped_win` 列 = 0 (閲覧も `browse_dropped_win` = 0)
- [ ] `results-….csv` の `replicas_at_window_start`・`replicas`・`replicas_changed_in_window` (yes/no)。**yes/no は台数が動いたかの粗い目安**で、解析は timeline から数え直す (`plan-pdist-k3.md` 追記 6)
- [ ] `reserved_avg_cores` (窓の平均の予約枠 [コア])、`n_samples` (18〜19 個)、`pending` 列 (終わりの Pending の Pod 数)
- [ ] `-times.csv`: `margin_start_s`・`margin_end_s` が全部プラス (Prometheus の区間が k6 の窓の内側)
- [ ] `timeline-….csv`: コンテナごとに `hpa_util_pct` が入っている (HPA がコンテナ別に見ている証拠)。`current_replicas` の最大が 12 に届いていない (HPA の上限に当たっていない)
- [ ] `events-….csv`: `New size: N; reason: cpu container resource utilization (percentage of request) above target` (台数を増やした理由) と `FailedScheduling:` で始まる行

**E. 全体の数え上げ**
```
grep -c 'BUNDLE-VS-LOSS2 START'   LOG     # 1
grep -c 'BUNDLE-VS-LOSS2 DONE'    LOG     # 1
grep -c '^==== \[cyc'             LOG     # 点の数
grep -c -- '---- deploy'          LOG     # アーム × サイクル
grep -c -- '---- 点のリセット'     LOG     # 点の数
grep -c '枠検査 OK'                LOG     # deploy の数 + 点の数
grep -c '枠不一致'                 LOG     # 0
```

---

## 5. 実際に照合した結果

### 5-1. 回数 (ログ `data/pdistk3sep3.log` と CSV の数え上げ)

| 項目 | 計画 | 実際 | 一致 |
|---|---|---|---|
| START 行 / DONE 行 | 1 / 1 | 1 (2026-11-21T19:16:30) / 1 (2026-11-22T06:58:10) | 一致 |
| アーム | `normal` のみ | `normal` のみ (60 点すべて) | 一致 |
| サイクル | 12 | 12 (開始は 19:16 から約 58 分おき) | 一致 |
| deploy (アームを立てた回数) | 12 (= 1 アーム × 12) | 12 | 一致 |
| 配合 | 5 (b100v0 / b50v150 / b50v300 / b75v200 / b0v300) | 5 配合 × 12 サイクル = 60。**配合ごとに 12 回**、同じ (サイクル, 配合) の重複なし | 一致 |
| 測定点 (`==== [cyc`) と「点のリセット」 | 60 | 60 と 60 | 一致 |
| `results-pdistk3sep3.csv` / `-times.csv` | 60 行 | 60 行 / 60 行 (45 列) | 一致 |
| 枠検査 OK | 72 (= deploy 12 + 点 60) | 72。「枠不一致」0 | 一致 |
| `start_ok` / `frames_ok` 列 | 全部 1 | 60/60 が 1、60/60 が 1 | 一致 |
| 開始台数 (リセット完了の行) | 全 Deployment 1/1 | 60 回とも全部 1/1 (redis-cart 含む) | 一致 |
| 窓の取りこぼし `dropped_win` | 0 | 60 点すべて 0 (閲覧 `browse_dropped_win` も 0)。`failed_rate` の最大 0.0001 | 一致 |
| k6 イメージ | START 行の digest | imageID の行 60 本すべてが `3d8e5c7f…89796e` を含む。「!! k6 のイメージが…一致しない」0 | 一致 |
| 載らない Pod (FailedScheduling) | 0 | **1 件**: cyc2 normal b75v200 (ログ 169 行、20:51:41 開始の点)。ほかの 59 点は 0 件 | 気になる点 (§6) |
| HPA の上限 12 台 | 届かない | `timeline` の `current_replicas` の最大 = 9 (payment)。届いていない | 一致 |

### 5-2. gRPC・limits・probe・枠

【事実】deploy 12 回すべてで: 「limits をコンテナ単位で上書き」「gRPC負荷分散: checkoutservice (checkout+img) / frontend (server+img) / recommendationservice (server+img)」の 3 行、「プローブ緩和: recommendationservice/server timeoutSeconds=5 (読み返し readiness/liveness=5/5)」が出ている。
【事実】「枠(req/上限lim)」の 12 行 (11 コンテナ) を、`plan/rightsize-pdist-k3-mc5.csv` と**全部突き合わせ**: requests 不一致 0。limits も、frontend 3000・catalog 3000・ad 1000・他はマニフェストの値 (cart 960、checkout 1200、currency 1600、email 300、payment 300、reco 1600、shipping 560、redis 500) で不一致 0。

### 5-3. ファイルの sha の照合 (START 行の `sha256[…]` とこのフォルダのコピー)

| 項目 | ログ (START 行) | このフォルダのコピー (sha256 先頭 12 桁) | 結果 |
|---|---|---|---|
| driver (`scripts/bundle-vs-loss2.sh`) | `d782dbedfb5b` | `d782dbedfb5b` | 一致 |
| checkout.js | `b4c48d3f2503` | `b4c48d3f2503` | 一致 |
| k6-job | `28b0a18ad4ad` | `28b0a18ad4ad` | 一致 |
| apply_rightsize | `6ccbd895b124` | `6ccbd895b124` | 一致 |
| rstable (枠の表) | `1e3cdb8e7b57` | `da673081f93b` | **不一致 (改行コードだけの差と確認)** |

rstable の食い違いの調べ: コピーの改行は LF (`\n`)。これを CRLF (`\r\n`) に変換して sha256 を取ると **`1e3cdb8e7b57` になりログと一致**した。つまり**内容は同じで、実験時のファイルは CRLF 改行だった** (【推測】Python の csv.writer が既定で CRLF を書くため。git に入れるとき LF に正規化されたと考えられる)。枠の値は §5-2 でログと全部一致している。
ログの `commit=c52e224+未コミットの変更あり` は、実験時のドライバが未コミットの変更を含んでいたという意味。driver の sha が一致しているので、**コピーのドライバは実験時と同じ**と言える。

### 5-4. 時刻・温度・周波数

【事実】`-times.csv` 60 行すべてで `margin_start_s` の最小 15.1 秒・`margin_end_s` の最小 3.1 秒 (負の値なし)。= Prometheus の区間 (280 秒) は全点で k6 の窓の内側。
【事実】周波数 (`freq_ghz`) 1.703〜1.800 GHz、温度の最大 59℃。起動前の周波数設定 (`pdistk3sep3-cpufreq-start.txt`) は `no_turbo=1`、P コア 2100 / E コア 1500 MHz で min = max (固定)。冷却待ちは 60 回とも 0 秒、開始時の温度の最高は 51℃。
【事実】点と点の間隔は 11.3〜13.0 分 (平均 11.7 分)。

### 5-5. HPA の動き

【事実】`timeline` では、frontend 等のコンテナごとに HPA の使用率が毎回入っている。「計測窓の中で台数が変わった」は 60 点中 35 点、変わらなかったのが 25 点 (`replicas_changed_in_window` 列とログの「!!」行の数が一致)。

---

## 6. 気になる点

1. **rstable の sha が不一致** (§5-3)。改行コードだけの差だが、実験時のファイルそのものはこのフォルダに無い。
2. **載らない Pod が 1 件**: cyc2 b75v200 (最も予約が大きい配合)。`plan-pdist-k3.md` の追記 6 に「ウォームアップ中の約 90 秒だけ Pending で、窓の前に載った」とある。解析 (`analyze_pdist_k3.py`) は「載らない」の印を付ける。
3. **START 行の `rates=[200 260]`・`browse=0周/s`・`開始2台` は実際には使われない** (点ごとのレートは `POINTS`、開始台数は `STARTS=1`)。読み違えやすい。
4. **deploy の見出し「枠は変更しない」は固定文言で、実際は枠を置換している** (`:417`)。
5. **窓の中で台数が変わった点が 35/60 ある**。HPA が窓の中でも動いているので、窓内の台数は一定ではない (解析は時間平均・最頻値で扱う)。`replicas_changed_in_window` は粗い目安 (`plan-pdist-k3.md` 追記 6)。
6. 「!! 生の記録: 記録が 2 つ未満の Pod 1 個」が 9 点で出た (途中で作られた・消えた Pod。ログの 172, 252, 287, 335, 464, 577, 737, 755, 964 行)。
7. **`plan-pdist-k3.md` の本文は古い設計** (§2 で説明)。実際の設計は追記 6 と `LAUNCH-COMMANDS.md:431`。
8. `analysis/` のスクリプトはこのフォルダでは動かない (§2.6)。`slide-table` を作るスクリプトは無い。
9. `k6-job.yaml` の sha はログと一致するので、コピーは実験時の版。

## 7. 確認できなかったこと
- 実験時の rstable のファイルそのもの (改行は推測)
- 解析結果の再計算 (今回はドライバとデータの照合が目的で、解析スクリプトは実行していない)
- 実験時の `km2/normal/` の中身 (コミット `88db95f` のものと sha256 一致を確認したのみ。06 は未コミットの変更ありの状態で走っている)
