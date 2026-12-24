# 07-pdist-k3-pair3 の手引き (ドライバとマニフェストが思ったとおりに動いたかを、自分の目で確かめる)

作成 2026-12-23。対象は `scripts/bundle-vs-loss2.sh` (700 行) と、それが呼ぶ補助スクリプト、および同居のマニフェスト `manifests/pairs*.yaml`。コードは変更していない。
手本は `../archive-202610/02-mix-cpu2/CHECKLIST.md`。このフォルダは pdist-k3 の**同居**。基準になる分離は `../06-pdist-k3-sep3/` (ドライバは同じで、`scripts/` の 10 ファイルは 06 と中身が同一 = cmp で確認)。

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
| ContainerResource | HPA の測り方の 1 つ。Pod 全体の平均ではなく、**コンテナごと**に「自分の requests に対する使用率」を見る。同居 Pod では中の全コンテナを見て、**一番高いもの**に合わせて台数が決まる |
| 安定化窓 (stabilization window) | HPA が台数を変える前に様子を見る秒数。増やす側 30 秒・減らす側 30 秒 |
| Service / Endpoints | Service = Pod 群への固定の宛先 (名前)。Endpoints = その Service が今振り分け先としている Pod の一覧。Ready でない Pod は一覧から外れる。同居では、**吸収された側の Service が同居 Pod を指すように selector を書き換えている** |
| headless Service (`-hl`) | 仲介せず全 Pod の IP を返す Service。クライアント側で振り分けるために使う |
| localhost 宛て | 同じ Pod の中のコンテナ同士は `localhost:ポート` で話せる。同居の効果の源 (Pod 外への通信が無くなる) |
| readiness probe | 「この Pod は仕事を受けてよいか」の定期検査。失敗すると NotReady (timeoutSeconds = 応答を待つ秒数、既定 1 秒) |
| Pending / FailedScheduling | Pod をノードに置けず待たされている状態 / その出来事 |
| 点 `b50v150` | 購入 50 周/秒 + 閲覧 150 周/秒。1 周は購入 = 商品→カート→購入、閲覧 = 商品を見るだけ |
| 引きずり | 同居 Pod の片方が、相方の需要のせいで、分離のときより多い台数に増えること |
| t_rel | k6 の Pod が Running になった時刻からの秒数。ウォームアップ 0–300、計測窓 300–600、解析の区間 310–590 秒 |

---

## 1. 全体像

**この実験が測るもの**: 2〜3 サービスを 1 Pod に同居させたアーム 7 つ (ペア 10 組 + 3 つ同居 1 組) を HPA 付きで動かし、5 配合の負荷をかけて、**同居 Pod が何台に落ち着くか**と確保した CPU 枠・使った CPU を測る。3 サイクル。`../06-pdist-k3-sep3/` の分離 12 回の台数と比べて、同居 Pod が分離より多くなった側を「引きずられた」と数える。
アームは 1 サイクルごとに先頭をずらして回す (`ROTATE_ARMS=1`)。各点は「全サービス 1 台に戻す → Ready を待つ → k6 開始と同時に HPA を作る」の順で、毎回同じ状態から始める。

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

### 2.2 `manifests/` — どのアームがどのファイルを使うか

アームごとに `apply_arm` (`bundle-vs-loss2.sh:240–329`) が、**分離 (`manifests/normal/`) から束ねる対象を除いて apply** し (`apply_normal_except`、`:231–238`)、そのあと同居のファイルを apply する。

| アーム (ログの名前) | ドライバの行 | 同居する組 (1 Pod に入るサービス) | 同居 Pod の Deployment (コンテナ名) | 束ねなかったサービス |
|---|---|---|---|---|
| `pairsP1b` | `:303–304` | **checkout + shipping**、**catalog + reco** (2 Pod) | `checkoutservice` (checkout / shipping)、`productcatalogservice` (server=catalog / recommendation) | frontend・cart・currency・payment・email・ad は分離のまま |
| `pairsP2` | `:297–299` | **frontend + cart**、**catalog + checkout** (2 Pod) | `frontend` (server / cartservice)、`productcatalogservice` (server=catalog / checkout) | currency・payment・shipping・email・reco・ad は分離のまま |
| `pairsP3` | `:300–301` | **frontend + catalog**、**checkout + currency** (2 Pod) | `frontend` (server / productcatalog)、`checkoutservice` (checkout / currency) | cart・payment・shipping・email・reco・ad は分離のまま |
| `pairsQ1` | `:307–309` | **frontend + currency**、**checkout + cart** (2 Pod) | `frontend` (server / currency)、`checkoutservice` (checkout / cartservice) | catalog・reco・payment・shipping・email・ad は分離のまま |
| `pairsQ2` | `:310–311` | **frontend + reco** (1 Pod) | `frontend` (server / recommendation) | 残り 8 サービスは分離のまま |
| `pairsQ3` | `:312–313` | **frontend + checkout** (1 Pod) | `frontend` (server / checkout) | 残り 8 サービスは分離のまま |
| `frontrecocatalog` (= 3 つ同居、論文の front3) | `:267–274` | **frontend + catalog + reco** (1 Pod、3 コンテナ) | `frontend` (server / recommendation / productcatalog) | cart・currency・checkout・payment・shipping・email・ad は分離のまま |

ペアの数: P1b 2 + P2 2 + P3 2 + Q1 2 + Q2 1 + Q3 1 = **10 組**、3 つ同居 1 組、計 11 組。分離のときに別 Pod だったサービスは、同居の Deployment に吸収された側の Deployment が無くなる (例: P2 は `cartservice`・`checkoutservice` の Deployment が無い)。

【事実】ログの「deploy:」行 (アームごと 3 回分が同じ) で、各アームに実際に存在した Deployment を確認した。例: pairsP2 は `adservice currencyservice emailservice frontend paymentservice productcatalogservice recommendationservice redis-cart shippingservice` (cart と checkout が無い)、frontrecocatalog は `adservice cartservice checkoutservice currencyservice emailservice frontend paymentservice redis-cart shippingservice` (catalog と reco が無い)。

#### ペアごとの宛先 (`*_SERVICE_ADDR`) — localhost か Service 名か

各 yaml の冒頭コメントと、`_ADDR` の行・`selector` の行を突き合わせた結果。**localhost にしたのは下の表の通信だけ**で、それ以外の宛先は全部 Service 名のまま。

| ファイル | localhost になった通信 (環境変数・行) | 吸収された側の Service の向き先 (selector) | 注意 |
|---|---|---|---|
| `pairsP1b.yaml` | checkout→shipping: `SHIPPING_SERVICE_ADDR=localhost:50051` (`:48`)。reco→catalog: `PRODUCT_CATALOG_SERVICE_ADDR=localhost:3550` (`:138`) | `shippingservice` → app=checkoutservice の Pod (`:163`)。`recommendationservice` → app=productcatalogservice の Pod (`:185`) | frontend は分離のままなので frontend→reco、frontend→shipping は Service 名 (同居 Pod に届く) |
| `pairsP2.yaml` | frontend→cart: `CART_SERVICE_ADDR=localhost:7070` (`:68`)。checkout→catalog: `PRODUCT_CATALOG_SERVICE_ADDR=localhost:3550` (`:158`) | `cartservice` → app=frontend (`:186`)。`checkoutservice` → app=productcatalogservice (`:208`) | cart の `REDIS_ADDR=redis-cart:6379` は Service 名 (redis は別 Pod) |
| `pairsP3.yaml` | frontend→catalog: `PRODUCT_CATALOG_SERVICE_ADDR=localhost:3550` (`:64`)。checkout→currency: `CURRENCY_SERVICE_ADDR=localhost:7000` (`:137`) | `productcatalogservice` → app=frontend (`:179`)。`currencyservice` → app=checkoutservice (`:202`) | frontend→currency は Service 名で checkout Pod に着く |
| `pairsQ1.yaml` | frontend→currency: `CURRENCY_SERVICE_ADDR=localhost:7000` (`:68`)。checkout→cart: `CART_SERVICE_ADDR=localhost:7070` (`:141`) | `currencyservice` → app=frontend (`:186`)。`cartservice` → app=checkoutservice (`:209`) | cart の `REDIS_ADDR=redis-cart:6379` は Service 名 |
| `pairsQ2.yaml` | frontend→reco: `RECOMMENDATION_SERVICE_ADDR=localhost:8081` (`:69`) | `recommendationservice` → app=frontend (`:120`)、port 8080 → targetPort 8081 | **reco のポートを 8080→8081 に変更** (frontend の 8080 と衝突するため。reco の probe も 8081)。reco→catalog は Service 名 (`:96`) |
| `pairsQ3.yaml` | frontend→checkout: `CHECKOUT_SERVICE_ADDR=localhost:5050` (`:68`) | `checkoutservice` → app=frontend (`:118`) | checkout の下流 (catalog / shipping / payment / email / currency / cart) は Service 名 |
| `front3/frontrecocatalogcart.yaml` | frontend→catalog: `localhost:3550`、frontend→reco: `localhost:8090` (reco を 8080→8090 に変更)、reco→catalog: `localhost:3550` (計 3 本) | `productcatalogservice` → app=frontend (checkout が catalog を呼ぶため)。reco の Service は無い (frontend からしか呼ばれない) | frontend→cart は `cartservice:7070` (Service 名。cart は別 Pod) |

【事実】gRPC 振り分け (`grpc_lb_patch.py`) は **Service 名宛ての `*_SERVICE_ADDR` だけ**を `-hl` 版に書き換え、localhost 宛ては触らない (`grpc_lb_patch.py:65–66`)。`-hl` の Service は元の Service の selector をそのまま写すので、同居 Pod を指す (`:101–106`)。`REDIS_ADDR` は `_SERVICE_ADDR` で終わらないので書き換え対象外。

#### redis-cart はどうなるか
- redis-cart は**どのアームでも束ねない**。別の Deployment で 1 台固定 (`:350`、HPA 無し = `make_hpa` は redis-cart を飛ばす `:386`)。枠はマニフェストのまま (requests 300m / limits 500m。枠の表の 300 と同値)。
- `normal/cartservice.yaml` は cartservice と redis-cart の 2 つを 1 ファイルに持つ。cart を同居に吸収するアームでは normal から cartservice.yaml を外すので redis-cart も消える → **`pairsP2` (`:298`) と `pairsQ1` (`:308`) は `manifests/redis-cart.yaml` を別に apply する**。cart を外さないアーム (P1b・P3・Q2・Q3) は normal の cartservice.yaml、front3 は `front3/cartservice.yaml` (normal と同一) で redis-cart が立つ。
- 同居アームの cart のコンテナは `REDIS_ADDR=redis-cart:6379` (Service 名) のまま。**redis が Pod の中に入ることは無い** (front3 の冒頭コメントに「cart+redis」とあるのは古い記述。下の「気になる点」)。
- 【事実】`redis-cart.yaml` の枠 (requests 300m / limits 500m) は normal の cartservice.yaml 内の redis と同じ。

#### マニフェスト全ファイルの一覧

| ファイル | 内容 | 呼ばれるか |
|---|---|---|
| `pairsP1b.yaml` `pairsP2.yaml` `pairsP3.yaml` `pairsQ1.yaml` `pairsQ2.yaml` `pairsQ3.yaml` | 上の表のとおり。いずれも Deployment 2 つ (Q2・Q3 は 1 つ)、吸収側の Service、ServiceAccount を含む。`frontend-external` (LoadBalancer) は作らない | 上の表の行 |
| `redis-cart.yaml` | 単独の redis-cart (Deployment と Service) | `:298` (P2)、`:308` (Q1) |
| `front3/` (10 ファイル) | `km2/variants/frontrecocatalogcart/` の写し (`diff -rq` で同一)。`adservice` `cartservice` `checkoutservice` `currencyservice` `emailservice` `paymentservice` `shippingservice` は normal と同一 | `:272–274` が、`kustomization`・`loadgenerator`・`hpa-percontainer` 以外を全部 apply |
| `front3/frontrecocatalogcart.yaml` | 3 つ同居の本体 (frontend + recommendation + productcatalog、`PORT=8090` の reco)。**末尾に HPA (`frontend`、Pod 平均 70%・1〜5 台) と `frontend-external` (LoadBalancer) が同梱** | `:274`。同梱の HPA は apply 直後に `kubectl delete hpa --all` (`:423`) で消され、`make_hpa` が作り直す |
| `front3/hpa-percontainer.yaml` | 別の HPA (コンテナ別、最大 4 台) | **呼ばれない** (`:273` で除外) |
| `front3/kustomization.yaml`・`front3/loadgenerator.yaml` | 目録・旧式の負荷 | **呼ばれない** |
| `normal/` (13 ファイル) | 分離のマニフェスト (06 と同一)。`apply_normal_except` が必要なものだけ apply | `:231–238`。`kustomization.yaml`・`loadgenerator.yaml` は呼ばれない |

【事実】`pairs*.yaml` 6 つは、コミット `331cb2f`・`88db95f` の同名ファイルと sha256 が一致 (実験時の版と同じ)。`front3/`・`normal/` も `88db95f` の `km2/variants/frontrecocatalogcart/`・`km2/normal/` と一致。

### 2.3 `k6/` (2 ファイル)

| ファイル | 何をするか | 誰が呼ぶか |
|---|---|---|
| `k6-job.yaml` | k6 の Job の雛形 (`__RATE__` 等を sed で埋める)。イメージは digest 固定 (`:25`) | `bundle-vs-loss2.sh:520` |
| `checkout.js` | 購入・閲覧の 2 シナリオを開ループで流し、計測窓の開始数・遅延・取りこぼしを JSON で出す。`CLOSE_EVERY` (`:36–45`) = 20 要求に 1 回接続を閉じる | k6 の Job 内 (ConfigMap `k6-script`、`:517`) |

### 2.4 `plan/` (3 ファイル、06 と同一)

| ファイル | 内容 | 誰が呼ぶか |
|---|---|---|
| `rightsize-pdist-k3-mc5.csv` | **枠の表**: frontend 910、checkout 155、cart 230、catalog 539、currency 367、payment 38、shipping 61、email 53、reco 586、ad 800、redis-cart 300 (m) | `apply_rightsize.py:87–88` (`RSTABLE`、`bundle-vs-loss2.sh:67`) |
| `make_rightsize_k3.py` | 表の作り方 (r = b50v150・1 台の CPU の 6 サイクル平均 ÷ 1.5。ad・redis は決め打ち) | 人 |
| `plan-pdist-k3.md` | 計画書。**本文 §1–§6 は 2 回目までの設計 (WARM 180・MEAS 240、開始 3・4 台、3 配合)**。3 回目の実際は末尾「追記 6」(5 配合、WARM/MEAS 300/300、開始 1 台、SU/SD 30/30) | 人が読む |

### 2.5 `data/` (8 ファイル。生データなので読み取り専用)

| ファイル | 中身 | 書いたもの |
|---|---|---|
| `pdistk3pair3.log` | 画面出力の全記録 | `:160` の tee |
| `stdout-pdistk3pair3.txt` | 起動コマンドのリダイレクト先。**ログと完全に同じ** (cmp で確認) | 起動コマンド |
| `results-pdistk3pair3.csv` | 主データ。1 行 = 1 点 (105 行、45 列) | `:631–658` |
| `results-pdistk3pair3-times.csv` | 時刻の表 (区間・窓・余裕・周波数・温度) | `_write_extras.py` |
| `results-pdistk3pair3-raw.csv` | CPU 時間の累計の生の記録 | `_write_extras.py` |
| `timeline-pdistk3pair3.csv` | 15 秒ごとの時系列 (コンテナごとの HPA 使用率・台数・Pending) | `sample_hpa.py` |
| `events-pdistk3pair3.csv` | 台数変更・載らない Pod のイベント | `collect_events.py` |
| `pdistk3pair3-cpufreq-start.txt` | 起動直後の周波数設定 (ドライバが `:166` で保存) | ドライバ |

### 2.6 `analysis/` (解析。06 と同じ内容)

| ファイル | 何をするか | 出力 |
|---|---|---|
| `analyze_pdist_k3.py` | 主判定。同居 Pod の台数 (窓内の最頻値) と分離 12 回の最頻値を比べ、引きずり・損・印を出す。3 つ同居は 3 メンバーを 1 観測として扱う | `analysis-pdistk3-3.txt` |
| `detail_pdist_k3.py` | 組 × 配合 × サイクルの詳細表 | `detail-pdistk3-3.csv/.md` |
| `loss_tavg_pdist_k3.py` | 損を「窓の時間平均の台数」で数える | `analysis-pdistk3-3-tavg.txt`、`loss-tavg-pdistk3-3.csv` |
| `tavg_replicas_pdist_k3.py` | 台数の時間平均 | `tavg-replicas-pdistk3-3.txt/.csv`、`loss-table-pdistk3-3.csv` |
| `sep_cycles_pdist_k3.py` | 分離 12 サイクルを並べ、代表サイクルを選ぶ | `sep-cycles-pdistk3-3.csv/.md` |
| `present_pdist_k3.py` | プレゼン用の 1 つの CSV | `present-pdistk3-3.csv` |
| `slide-table-pdistk3-3.md/.csv` | スライド用の表。作るスクリプトは無い (手で写した表、【推測】) | — |

【事実】`analyze_pdist_k3.py` は `../summer2026/` から結果を、ほかの 5 本は `/home/mizuki/…/summer2026/` の絶対パスで読む。**このフォルダのままでは動かない**。出力は入っている。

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

### 4.1 同居に特有の確認

- [ ] `---- deploy <アーム>` ごとに、**そのアームに無いはずの Deployment が存在しない** (上の §2.2 の表と「deploy:」行を突き合わせる。例: pairsQ3 に `checkoutservice` が無い)
- [ ] 「gRPC負荷分散: <Deployment> (<コンテナ>+img …)」の行に、同居 Pod の Deployment (例: `frontend (server+img, recommendation+img)`) が出ている
- [ ] 「プローブ緩和: <Deployment>/<reco のコンテナ名>」の名前が、そのアームで reco が入っている場所と一致 (P1b = `productcatalogservice/recommendation`、Q2・front3 = `frontend/recommendation`、それ以外 = `recommendationservice/server`)
- [ ] 同居 Pod の台数は、ホストの Deployment (例: P2 の `frontend`) の `current_replicas` で見る。HPA は同居 Pod の**全コンテナの使用率の最大**で決める (`timeline` で同じ Deployment の 2 コンテナそれぞれに `hpa_util_pct` が出る)

---

## 5. 実際に照合した結果

### 5-1. 回数 (ログ `data/pdistk3pair3.log` と CSV の数え上げ)

| 項目 | 計画 | 実際 | 一致 |
|---|---|---|---|
| START 行 / DONE 行 | 1 / 1 | 1 (2026-11-22T06:58:11) / 1 (2026-11-23T03:53:05)。06 の DONE (06:58:10) の 1 秒後に開始 | 一致 |
| アーム | 7 (pairsP1b / P2 / P3 / Q1 / Q2 / Q3 / frontrecocatalog) | 7 アームがすべて、各 15 点 | 一致 |
| サイクル | 3 | 3 (開始 11-22 06:58、13:55、20:54。約 7 時間おき) | 一致 |
| アームの順 (回転) | サイクルごとに 1 つずつ左へ | cyc1: P1b P2 P3 Q1 Q2 Q3 front3 / cyc2: P2 P3 Q1 Q2 Q3 front3 P1b / cyc3: P3 Q1 Q2 Q3 front3 P1b P2 | 一致 |
| deploy | 21 (= 7 × 3) | 21 | 一致 |
| 配合 | 5 | 5 配合 × 7 アーム × 3 サイクル = **105 点**。アーム × 配合ごとに 3 回、重複なし | 一致 |
| 測定点 / 点のリセット | 105 / 105 | 105 / 105 | 一致 |
| `results-pdistk3pair3.csv` / `-times.csv` | 105 行 | 105 行 / 105 行 (45 列) | 一致 |
| 観測数 (ペア×配合×サイクル) | 11 組 × 5 × 3 = 165 | 105 点から (Q2・Q3・front3 は 1 点が 1 組、P 系・Q1 は 1 点が 2 組) 165 になる (`analysis-pdistk3-3.txt` の「観測: 165」と整合。再計算はしていない) | — |
| 枠検査 OK | 126 (= 21 + 105) | 126。「枠不一致」0 | 一致 |
| `start_ok` / `frames_ok` 列 | 全部 1 | 105/105 が 1、105/105 が 1 | 一致 |
| 開始台数 | 全 Deployment 1/1 | 105 回のリセット完了で、存在する全 Deployment が 1/1 (redis 含む) | 一致 |
| 窓の取りこぼし `dropped_win` | 0 | 105 点すべて 0 (閲覧も)。`failed_rate` の最大 0 | 一致 |
| k6 イメージ | START 行の digest | imageID の行 105 本すべてが `3d8e5c7f…89796e` を含む | 一致 |
| 載らない Pod (FailedScheduling) | 0 | **4 点で 1〜3 件** (§6)。ほかの 101 点は 0 件 | 気になる点 |
| HPA の上限 12 台 | 届かない | `current_replicas` の最大 9。届いていない | 一致 |

### 5-2. アームごとの gRPC・probe・枠の照合

【事実】アームごとに 3 サイクル分 (3 回ずつ) 確認:

| アーム | gRPC 差し替え (`grpc_lb_patch.py:98` の行) | probe 緩和 (5 秒、読み返し 5/5) |
|---|---|---|
| pairsP1b | checkoutservice (checkout)、frontend (server)、productcatalogservice (recommendation) | productcatalogservice/recommendation |
| pairsP2 | frontend (server)、productcatalogservice (checkout)、recommendationservice (server) | recommendationservice/server |
| pairsP3 | checkoutservice (checkout)、frontend (server)、recommendationservice (server) | recommendationservice/server |
| pairsQ1 | checkoutservice (checkout)、frontend (server)、recommendationservice (server) | recommendationservice/server |
| pairsQ2 | checkoutservice (checkout)、frontend (server, recommendation) | frontend/recommendation |
| pairsQ3 | frontend (server, checkout)、recommendationservice (server) | recommendationservice/server |
| frontrecocatalog | checkoutservice (checkout)、frontend (server, recommendation) | frontend/recommendation |

どのアームも reco のコンテナに probe 緩和が当たっている (06 の修正前に起きていた「P1b の reco に当たらない」不具合は直っている)。
【事実】「枠(req/上限lim)」の 21 行 (全コンテナ) を `plan/rightsize-pdist-k3-mc5.csv` と**全部突き合わせ**: requests 不一致 0。limits も frontend 3000・catalog 3000・ad 1000、他はマニフェストの値で不一致 0。同居 Pod のコンテナは、それぞれ自分のサービスの枠を持っている (例: frontrecocatalog の frontend Pod = 910 + 586 + 539 = 2035m)。

### 5-3. ファイルの sha の照合 (START 行の `sha256[…]` とこのフォルダのコピー)

| 項目 | ログ | コピー (先頭 12 桁) | 結果 |
|---|---|---|---|
| driver | `d782dbedfb5b` | `d782dbedfb5b` | 一致 |
| checkout.js | `b4c48d3f2503` | `b4c48d3f2503` | 一致 |
| k6-job | `28b0a18ad4ad` | `28b0a18ad4ad` | 一致 |
| apply_rightsize | `6ccbd895b124` | `6ccbd895b124` | 一致 |
| rstable | `1e3cdb8e7b57` | `da673081f93b` | **不一致 (改行コードの差だけ)** |

rstable: コピーは LF 改行。CRLF に変換して sha256 を取ると `1e3cdb8e7b57` になりログと一致。内容は同じで、実験時のファイルは CRLF 改行だった (【推測】Python の csv.writer の既定。git で LF に正規化)。START 行は `commit=88db95f` で「未コミットの変更あり」の印は無い (06 は `c52e224+未コミットの変更あり`)。

### 5-4. 時刻・温度・周波数
【事実】`-times.csv` 105 行すべてで `margin_start_s` の最小 13.9 秒・`margin_end_s` の最小 3.9 秒 (負なし)。周波数 1.707〜1.800 GHz、温度の最大 59℃。`pdistk3pair3-cpufreq-start.txt` は `no_turbo=1`、P 2100 / E 1500 MHz で min = max。冷却待ちは最長 1 秒、開始時の温度の最高 48℃。点の間隔は 11.3〜13.7 分 (平均 11.9)。

### 5-5. HPA の動き
【事実】`timeline` に、同居 Pod の各コンテナの `hpa_util_pct` が全サンプルで入っている (例: pairsP2 の `frontend/server`・`frontend/cartservice`、frontrecocatalog の `frontend/server`・`recommendation`・`productcatalog` が各 570 サンプル全部)。= ContainerResource の HPA がコンテナ別に働いた。「計測窓の中で台数が変わった」は 105 点中 54 点、変わらなかったのが 51 点 (ログの「!!」行 54 本と一致)。

---

## 6. 気になる点

1. **載らない Pod (FailedScheduling) が 4 点**。**4 点とも b75v200** (最も予約が大きい配合): cyc1 pairsP2 (3 件)、cyc2 pairsP1b (1 件)、cyc3 pairsQ3 (1 件)、cyc3 pairsP2 (1 件)。`plan-pdist-k3.md` 追記 6 によると、cyc1 P2 は reco の 4 台目が窓の頭まで Pending、P1b は frontend の Pod がウォームアップ中だけ Pending。**pairsP2 の cyc1 と cyc3 の b75v200 は、点の終わりに Pending の Pod が 1 つ残っている** (`results` の `pending` 列 = 1)。ノードの CPU 予約が 16 コア近くまで埋まる配合で、台数が「本来の台数」より少なく見える可能性がある。解析は「載らない」の印を付ける。
2. **rstable の sha が不一致** (改行コードだけ、§5-3)。
3. **窓の中で台数が変わった点が 54/105**。窓内の台数は一定ではない (解析は最頻値・時間平均)。
4. 「!! 生の記録: 記録が 2 つ未満の Pod 1 個」が 20 点で出た (途中で作られた・消えた Pod)。
5. **`front3/frontrecocatalogcart.yaml` の冒頭コメントが実態と違う**: 「frontend + recommendation + productcatalog + cartservice (+ redis)」と書かれているが、実際のコンテナは 3 つ (server / recommendation / productcatalog) で、cart と redis は別 Pod (`CART_SERVICE_ADDR=cartservice:7070`)。ドライバのコメント (`:270`) と `plan-pdist-k3.md` が「名前は旧計画の名残」と説明している。同じファイルに同梱の HPA (Pod 平均 70%・1〜5 台) と LoadBalancer Service があるが、前者は `:423` で消される。
6. **START 行の `rates=[200 260]`・`browse=0周/s`・`開始2台` は使われない値**、deploy 見出しの「枠は変更しない」は固定の文言 (実際は枠を置換)。読み違えやすい (06 と同じ)。
7. **pairsQ2 は reco のポートを 8081、front3 は 8090 に変えている** (frontend の 8080 と衝突回避)。分離の reco (8080) と条件が違う点。
8. 同居 Pod の枠は、分離のときの各サービスの枠の**合計**になっている。台数の決まり方は「コンテナごとの最大使用率」なので、**「同居 Pod の `current_replicas`」を 1 つの数として分離の台数と比べる**のが解析の方式。
9. `plan-pdist-k3.md` の本文は古い設計 (§2.4)。`analysis/` はこのフォルダでは動かない (§2.6)。
10. `extract_redis.py` はこの実験では呼ばれない (コピーはあるが使われていない)。

## 7. 確認できなかったこと
- 実験時の rstable のファイルそのもの (改行は推測)
- 解析結果の再計算 (今回はドライバとデータの照合が目的)
- 165 観測の内訳 (解析出力の記載を読んだだけ)
