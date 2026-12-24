# 09-coloc-sn2-main1 の手引き (ドライバとマニフェストが思ったとおりに動いたかを、自分の目で確かめる)

作成 2026-12-23。対象は `scripts/run_coloc2.sh` (262 行) と、それが呼ぶ補助スクリプト (`coloc_point.py` 335 行・`check_arm.py` 92 行・`hpa_sample.py` 71 行・`make_manifests.py` 225 行ほか)、および同居のマニフェスト `manifests/arm-p*.yaml`・`hpa-*.yaml`・`base-c2.yaml`・`sep-restore.yaml`。コードもデータも変更していない。
手本は `../../OB/06-pdist-k3-sep3/GUIDE.md` と `../../OB/07-pdist-k3-pair3/GUIDE.md`。同じ形に揃えた。
このフォルダは SN (Social Network) の**同居 HPA 実証**。分離 (1 Pod 1 サービス) を 12 サイクル、同居 5 アーム (7 組) を 3 サイクル、それぞれ HPA 付きで 5 配合の負荷にかけ、**同居 Pod が何台に落ち着くか**を測る。基準になる「ρ の測定」は `../08-rho-sn1/` (枠もそこから作った)。

**表記の約束**
- 【事実】= ログ・CSV・ファイルを実際に数えたり計算したりして確かめたこと
- 【推測】= 確かめていないこと
- 行番号は、このフォルダの `scripts/` にあるコピーの行番号 (`run_coloc2.sh:176` など)。ほかのファイルは `ファイル名:行` (`arm-pA.yaml:13` など)。
- 「デスクトップ」= 実験を回したマシン。ログ中の `/home/mizuki/ダウンロード/DeathStarBench/rendered/` はそのマシン上の場所。
- 照合に使った計算は node の一時スクリプトで行った (リポジトリには置いていない。§7)。

---

## 0. 先に知っておく用語 (初学者向けの補足)

08 の手引き (`../08-rho-sn1/GUIDE.md` §0) にある語 (U・C・点・ρ・g など) は同じ意味。ここでは 09 で増える語を足す。

| 用語 | 一言の説明 |
|---|---|
| Deployment | 「この Pod を何台動かす」と Kubernetes に宣言するもの。台数 (replicas) はここで決まる |
| Pod | コンテナ (サービスのプログラム) を入れる箱。分離 = 1 Pod 1 サービス、同居 = 1 Pod に 2 サービス |
| requests (予約枠) | 「この CPU 量は確保してほしい」という予約 (m = ミリコア)。**HPA が使用率を測る分母** (使用率 = 使った CPU ÷ requests) |
| limits (上限) | これ以上は使わせない上限。ここでは全コンテナ 12800m で実質かからない (絞り記録は `cpu-all.csv` の `throttle_pct_max`) |
| HPA | 使用率が目標 (ここでは 70%) を超えると台数を自動で増やし、下回ると減らす仕組み。ここでは最小 1・最大 12 台 |
| ContainerResource | HPA の測り方の 1 つ。Pod 平均ではなく**コンテナごと**に「自分の requests に対する使用率」を見る。同居 Pod (コンテナ 2 つ) では**2 つのうち大きい方の必要台数**で台数が決まる |
| 安定化窓 (stabilization window) | HPA が台数を変える前に様子を見る秒数。ここでは増やす側 30 秒・減らす側 30 秒 |
| Service / Endpoints | Service = Pod 群への固定の宛先 (名前)。Endpoints = その Service が今振り分け先としている Pod の一覧 (Ready な Pod だけ)。同居では**吸収された側の Service が、同居 Pod を指すように selector を書き換えてある** |
| selector / targetPort | selector = Service がどの Pod を宛先にするかのラベル。targetPort = Pod の中のどのポートに届けるか |
| localhost 宛て (127.0.0.1) | 同じ Pod の中のコンテナ同士は `127.0.0.1:ポート` で話せる (Pod の外のネットワークを通らない) |
| ConfigMap | 設定ファイルを Kubernetes に置いておくもの。SN の各サービスは `service-config.json` (相手の宛先一覧) を ConfigMap から読む |
| Lua | nginx の中で動く小さなプログラム。nginx-thrift は Lua で各サービスを呼ぶ (`wrk2-api/…/read.lua` など) |
| 分離 `sep` / 同居アーム `pA`〜`pE` | sep = 全サービス別 Pod。pA〜pE = 2 サービスを 1 Pod に同居させたもの (§2.1) |
| 組 (ペア) | 同居させる 2 サービス。ホスト (呼ぶ側の Deployment に Pod ができる) とゲスト (吸収される側、台数 0) |
| 経路違い (Δρ = ∞) | 一方が読みでは動かず (β≈0、投稿だけ)、他方が読み・投稿の両方で動く組。ρ = ν/β の差が無限大 |
| Δρ・Δg | 組の 2 サービスの ρ の差・g = β/ν の差 |
| 引きずり | 同居 Pod の片方が、相方の需要のせいで、分離のときより多い台数に増えること。判定は「同居 Pod の台数の最頻値 > 分離の 2 サービスの最頻値の小さい方」(`analyze_main.py:13`) |
| 損 [台]・損 [m] | 損 [台] = Σ(同居 Pod の窓の時間平均の台数 − 分離のときの台数) を組の 2 サービスで足したもの (主)。損 [m] = 同じ式を各サービスの枠で重み付け (= 同居台数 × 枠の和 − Σ分離台数 × 枠、参考) |
| 時間平均の台数 | 計測窓の中で 15 秒ごとに記録した HPA の現在台数の単純平均 (`coloc_point.py:13`) |
| 最頻値 (mode) | 窓の中の記録のうち一番多かった台数。同数なら空欄 (`mode_tie`) |
| 窓 | k6 開始 +310〜+590 秒 (慣らし 300 秒のあと、計測 300 秒の両端 10 秒を削った 280 秒) |
| partial_pods | 窓の途中で生まれた/消えた Pod の数。台数が窓の中で変わったことの目安 |
| invalid_pods | CPU の記録が 2 個未満だった Pod の数 (窓の始めに消えた Pod など) |
| 開ループ (k6) | 応答が遅くても「1 秒に何回」を守って打ち続ける負荷。出せないと取りこぼし (dropped) |
| sha256 | ファイルの中身の指紋。1 文字でも変わると全く違う値になる |

---

## 1. 全体像

**この実験が測るもの**: 分離と 5 つの同居アームを HPA (コンテナ別 CPU 70%、1〜12 台) にかけ、5 配合 (U400C100・U800C0・U0C200・U200C200・U800C50) を流して、**窓の時間平均の台数**を測る。分離 12 回の台数を基準に、同居 Pod が分離より多い台数になった (= 引きずられた) かを数える。事前登録 (`plan/PREREG-main.md`) の予測は「**経路が同じ組は引きずらず、経路違いの組は基準以外の配合で引きずる**」。
実行は 2026-12-18 04:50:30〜12-19 11:44:52 (所要 30.9 時間、【事実】`data/run.log` の START 行と DONE 行)。計画は `plan/PLAN-main.md`、起動記録は `plan/LAUNCH.md` (起動コマンドの原文もそこ)。

**構成**: 分離 12 サイクル × 5 配合 = 60 点、同居 3 サイクル × 5 アーム × 5 配合 = 75 点、計 **135 点**。同居のアームの順はサイクルごとに 1 つずつ左に回す (`run_coloc2.sh:258`)。点の順番 (配合) は (サイクル, アーム) ごとにシャッフル (`:249`)。**アームごとに SN を立て直す** (`REBUILD_EACH_ARM=1`、`:243`)。分離はサイクルごとに立て直す (1 サイクル 1 アーム)。計 27 回の立て直し (分離 12 + 同居 15)。

### 1.1 ドライバの処理の流れ (行番号は `scripts/run_coloc2.sh`)

```
run_coloc2.sh
 ├ 設定を読む (19–50)                 値は ${変数:-既定値}。START 行の値が実際の設定 (§4-A)。REBUILD_EACH_ARM の既定は 0 (38) だが本番は起動コマンドで 1
 ├ 出力フォルダ作成 (51)、ログへ二重書き出し (52)、見出し付き CSV (53–59)
 ├ 記録係の関数 recorder (71–75) を裏で起動 (74): 15 秒ごと (44) に hpa_sample.py で HPA・Deployment・Pod の状態を hpa-timeline.csv へ
 ├ START 行 (61)、rho-sn との同一性チェック (62)、起動時ファイルの sha256 (63–64) ← 08 と違い sha256 がログに出る
 ├ 関数の定義 (66–252)
 │    stop 67、phase 68、ensure_promq 78–83、posts 85、cool_down 96–101 (CPU 温度 70℃ 以下まで最長 600 秒)、
 │    job 104–115 (k6 を 1 回)、fill 117–120、check_fixed 122–128、check_db 130–133、smoke_http 136–139、
 │    check_arm 141–158 (check_arm.py で台数・コンテナ・Service・Endpoints・枠 + 投稿と読みの疎通)、check_lua 160–164、
 │    count_local 166–172 (localhost の接続数)、set_arm 175–184、prep_point 186–190、run_point 192–218、rebuild 220–238、run_cycle 240–252
 └ メインループ (254–261)
     for フェーズ sep → coloc (254)
       sep: for サイクル 1〜12 (256) → run_cycle sep
       coloc: for サイクル 1〜3 (258) → アームの並びを回して run_cycle
     run_cycle (240–252)
       for アーム
         [先頭のアーム or coloc] rebuild (243 → 220–238)
            ├ setup_rho.sh で namespace を作り直し (223)、全部 1 台・HPA 無しを確認 check_fixed (230)
            ├ cpufreq 保存 + no_turbo 確認 (231–232)、Pod 一覧・イメージ digest を保存 (233–234)
            ├ 事前投稿 15 万件 fill (235 → 117–120)
            └ 温め: U400 を 240 秒 (236–237)
         set_arm (245 → 175–184)
            ├ HPA を全部消す (176)
            ├ sep-restore.yaml を apply (177)  = 分離の部品 (6 Deployment + 5 Service) に戻す
            ├ 同居なら arm-<アーム>.yaml を apply (178)
            ├ 吸収された側 (ゲスト) の Deployment を 0 台に (179)、それ以外の処理サービスを START_REPLICAS=1 台に (180)
            ├ Ready を待つ (181)、check_arm (182)、同居なら check_lua (183)
         cpufreq・Pod 一覧・全オブジェクト yaml を保存 (246–248)
         配合をシャッフル (249–250)
         for 点 (251) → run_point (192–218)
            ├ no_turbo の確認 (194)、見出し (195)、ラベル (196–197)
            ├ cool_down (198)
            ├ prep_point (199 → 186–190): HPA を消し (187)、1 台に戻し (188)、check_arm point-start (189)、check_db (190)
            ├ 投稿数 pb・memcached 統計・再起動回数 (201)
            ├ **HPA を apply** (202: hpa-<アーム>.yaml)  ← k6 を起動する (207) より先
            ├ 横で動かす (205–206): 慣らしの直後に FailedScheduling を取る / 計測の中ほどで localhost の接続数を数える (約 k6 開始 +450 秒)
            ├ k6 を 1 回: 慣らし 300 + 計測 300 秒 (207 → 104–115)
            ├ 窓の終わり +30 秒まで待つ (209)、promq 確認 (210)、投稿数 pa・統計・再起動回数 (211)
            ├ イベント (SuccessfulRescale・FailedScheduling) を保存 (212)
            ├ coloc_point.py で 1 点ぶんの記録 (214–216)
            └ HPA を消す (217)、phases.csv に 1 行 (218)
 DONE 行 (262)    解析は別に手で実行 (analysis/analyze_main.py)
```

止める条件 (`stop` を呼ぶ行): 立て直しの失敗 (`:228`)、全部 1 台・HPA 無しが確認できない (`:128`)、1 台固定のサービスが 1 台でない (`:133`)、アーム切り替えの失敗 (`:245`)、点の始めの台数戻し・Endpoints・疎通が揃わない (`:189`)、周波数の固定が外れた (`:194`・`:232`)、HPA の apply の失敗 (`:202`)、投稿が 15 万件の 95% に届かない (`:120`)、nginx の Lua の書き換えが効いていない (`:164`)。点の失敗 (k6 が終わらない等) では止めず status に残す。
【事実】`DONE (中止)` は無く、最後の行は `DONE 2026-12-19T11:44:52+09:00`。

### 1.2 `scripts/` (8 ファイル) の役割

| ファイル | 何をするか | 誰が呼ぶか |
|---|---|---|
| `run_coloc2.sh` | ドライバ本体 | 人が起動 (原文は `plan/LAUNCH.md` の main1: `SEP_CYCLES=12 COLOC_CYCLES=3 REBUILD_EACH_ARM=1 nohup bash …/run_coloc2.sh`) |
| `check_arm.py` | アームの状態確認 (読むだけ)。吸収された Deployment が 0 台か、同居 Pod のコンテナ名の並び、Service の selector と Endpoints の IP・ポート、**枠 (requests) が表どおりか** (`frames_ok`)。違えば exit 1 | `:143` |
| `coloc_point.py` | 1 点ぶんの記録。k6 の結果、窓の時間平均の台数・最頻値、予約枠、ノード CPU・softirq、localhost の接続、status を 91 列の `results.csv` ほかに書く | `:216` |
| `hpa_sample.py` | `kubectl get hpa,deploy,pods` の JSON から、コンテナごとに 1 行 (HPA が見た使用率・現在/希望/Ready 台数・Pending 数) を hpa-timeline.csv に出す | `:72` (15 秒ごとに裏で) |
| `make_manifests.py` | マニフェスト一式 (`arm-p*.yaml`・`hpa-*.yaml`・`base-c2.yaml`・`sep-restore.yaml`・`arms.json`・`frames.csv`) を作る。**実験時には呼ばれない** (事前に実行して生成物を置く) | 人 |
| `setup_rho.sh` | 立て直し。08 と同一の中身 (sha256 が同じ。§5-3) | `:223` |
| `rho.js` | k6 のシナリオ。08 と同一 (sha256 が同じ) | k6 の Job 内 (`:229` の ConfigMap) |
| `memstats.py` | memcached の統計。08 と同一 | `:87` |

`make_manifests.py` は、`rendered/rho-sn/sn-test-state3-nosave.yaml` (= 08 のマニフェスト) と `rendered/rho-sn1/results.csv` (= 08 の結果) を読んで生成する (`make_manifests.py:41-44`)。

---

## 2. ファイルごとの役割 (続き)

### 2.1 アームごとの表 (`plan/arms.json`・`make_manifests.py:54-60`・`manifests/arm-p*.yaml`・`hpa-p*.yaml`・`plan/frames.csv` を突き合わせた)

**7 組 = 5 アーム**。pA と pB は 2 組を同時に同居させる (サービスが重ならない組を 1 アームに入れる、`make_manifests.py:5-9`)。

#### (1) どのサービスとどのサービスを同居させたか・組の性格

| アーム | 同居させた組 (ホスト + ゲスト) | 同居 Pod (Deployment 名: コンテナ) | Pod の枠 (requests 合計) | 組の性格 (出所は §2.1-(5)) |
|---|---|---|---|---|
| pA | **nginx-thrift + user-timeline** | `nginx-thrift`: nginx-thrift / user-timeline-service (`arm-pA.yaml:15-146`) | 2050 + 249 = 2299m | **Δρ 0.399** (読みの入口と読みの本体。どちらも ρ が有限) |
| pA | **compose-post + post-storage** | `compose-post-service`: compose-post-service / post-storage-service (`arm-pA.yaml:193-262`) | 146 + 549 = 695m | **経路違い (Δρ = ∞)** (compose は投稿だけ、post-storage は読み書き両方) |
| pB | **nginx-thrift + compose-post** | `nginx-thrift`: nginx-thrift / compose-post-service (`arm-pB.yaml:14-145`) | 2050 + 146 = 2196m | **経路違い (Δρ = ∞)** |
| pB | **user-timeline + post-storage** | `user-timeline-service`: user-timeline-service / post-storage-service (`arm-pB.yaml:192-261`) | 249 + 549 = 798m | **Δρ 0.217** (PREREG は 0.216 と書く。§6-4) |
| pC | **compose-post + user-timeline** | `compose-post-service`: compose-post-service / user-timeline-service (`arm-pC.yaml:35-105`) | 146 + 249 = 395m | **経路違い (Δρ = ∞)** |
| **pD** | **compose-post + text** | `compose-post-service`: compose-post-service / text-service (`arm-pD.yaml:35-105`) | 146 + 87 = 233m | **投稿だけで動く者どうし**。ρ は定義外 (β≈0)。**Δg = 0.0008** (g = β/ν が −0.0017 と −0.0009) = **近い組**。affinity 28.0 MB (`plan/LAUNCH.md` の記述。出所は未確認) |
| **pE** | **compose-post + unique-id** | `compose-post-service`: compose-post-service / unique-id-service (`arm-pE.yaml:35-105`) | 146 + 12 = 158m | 同じく投稿だけで動く者どうし。**Δg = 0.0145** (g が −0.0017 と 0.0128)。affinity 4.5 MB (`plan/LAUNCH.md`、出所未確認) |
| sep | (同居なし) | 13 処理サービスが各 1 Pod (`hpa-sep.yaml`) | — | 基準 |

吸収された側 (ゲスト) の Deployment は 0 台にされる (`run_coloc2.sh:179`)。吸収される Deployment は pA = user-timeline・post-storage、pB = compose-post・post-storage、pC = user-timeline、pD = text、pE = unique-id (`arms.json` の `absorbed`)。

**pD・pE が何の組か** (`plan/PREREG-main.md:7-9`・`plan/PLAN-main.md`・`plan/LAUNCH.md` の 12/17 の決定から): 12/17 にユーザが「compose + unique-id と compose + text を加えよう」と決めて足した。どちらも**経路違いの組ではなく、投稿だけで動くサービスどうしの「近い組」** (Δρ は定義外なので、代わりに g = β/ν の差 Δg で近さを見る)。予測は 5 配合とも引きずらない (損 0)。pD は Δg が最小級 (0.0008)、pE は compose の仲間のうち投稿だけで動く組の中では Δg が大きい側 (0.0145) と LAUNCH.md は説明するが、**この「最大」の比較対象 (候補の一覧) は資料に無く未確認** (§6-5)。
**「Δρ が小さい組」は入っていない**: `plan/PREREG-main.md:7` のとおり有限の Δρ は 0.399 (nginx+user-timeline) と 0.216〜0.217 (user-timeline+post-storage) の 2 組だけで、`plan/LAUNCH.md` の「本番に入っていないもの」に「Δρ が小さい組を加える (12/17 のタスク) は今回入っていない」とある。

#### (2) 同居 Pod の中で相方を localhost で呼んでいるか、Service 名か

| アーム・組 | 呼び方 | 該当する yaml の行 | 吸収された側の Service の向き (selector と targetPort) |
|---|---|---|---|
| pA: nginx → user-timeline | **localhost**。nginx の Lua `user-timeline/read.lua` の宛先を `"127.0.0.1", 9090` に書き換えた ConfigMap `nginx-lua-c2pa` を、nginx のコンテナにファイル 1 つ単位で重ねてマウント | 書き換え: `arm-pA.yaml:13`。マウント: `:67-69`、volume `:139-141`。user-timeline の containerPort 9090: `:74` (nginx 8080 とぶつからない) | Service `user-timeline-service`: selector `service: nginx-thrift` (`:158-159`)、targetPort 9090 (`:157`) |
| pA: compose → post-storage | **localhost**。compose の `service-config.json` の写し (ConfigMap `compose-post-service-c2pa`) で、`post-storage-service` の項目を `"addr": "127.0.0.1", "port": 9091` に | 書き換え: `arm-pA.yaml:171`。ゲスト側 (`post-storage-service-c2pa`) は自分の待ち受けポートを 9091 に: `:187`、containerPort 9091: `:238`。volume `:257-261` | Service `post-storage-service`: selector `service: compose-post-service` (`:275-276`)、targetPort 9091 (`:274`) |
| pB: nginx → compose | **localhost**。Lua `post/compose.lua` を `"127.0.0.1", 9090` に (ConfigMap `nginx-lua-c2pb`) | 書き換え: `arm-pB.yaml:11`。マウント: `:66-68`、volume `:138-140`。compose の containerPort 9090: `:73` | Service `compose-post-service`: selector `service: nginx-thrift` (`:157-158`)、targetPort 9090 (`:156`) |
| pB: user-timeline → post-storage | **localhost** (C++ の設定の写し `user-timeline-service-c2pb`) | 書き換え: `arm-pB.yaml:170`。ゲスト側 `post-storage-service-c2pb`: `:186`、containerPort 9091: `:237` | Service `post-storage-service`: selector `service: user-timeline-service` (`:274-275`)、targetPort 9091 (`:273`) |
| pC: compose → user-timeline | **localhost** (`compose-post-service-c2pc`) | 書き換え: `arm-pC.yaml:12`。ゲスト側 `user-timeline-service-c2pc`: `:28`、containerPort 9091: `:80` | Service `user-timeline-service`: selector `service: compose-post-service` (`:117-118`)、targetPort 9091 (`:116`) |
| pD: compose → text | **localhost** (`compose-post-service-c2pd`) | 書き換え: `arm-pD.yaml:14`。ゲスト側 `text-service-c2pd`: `:30`、containerPort 9091: `:80` | Service `text-service`: selector `service: compose-post-service` (`:117-118`)、targetPort 9091 (`:116`) |
| pE: compose → unique-id | **localhost** (`compose-post-service-c2pe`) | 書き換え: `arm-pE.yaml:13`。ゲスト側 `unique-id-service-c2pe`: `:29`、containerPort 9091: `:80` | Service `unique-id-service`: selector `service: compose-post-service` (`:117-118`)、targetPort 9091 (`:116`) |
| sep (全部) | **Service 名** (`base-c2.yaml` の各 `service-config.json` は相手の Service 名 + ポート 9090。nginx は Lua が `<名前>` + `k8s_suffix`) | `base-c2.yaml` | Service は元のまま (各サービス自身の Pod) |

要点:
- **localhost にしたのは上の表の「ホスト → ゲスト」の呼び出しだけ**。C++ サービスどうし (両方 9090) は待ち受けがぶつかるので、同居アームの中だけゲストを 9091 で待ち受けさせる (`make_manifests.py:17-23`)。nginx は 8080 なので相手は 9090 のまま。
- **同居 Pod に着く他の呼び手は、Service 名のまま**。例: pA で user-timeline (nginx Pod の中) が post-storage を呼ぶときは Service 名 `post-storage-service` を引き、Service の selector がいまは compose の Pod を指すので、compose Pod の 9091 に着く (= 同居ではなく Pod 間の通信)。home-timeline が post-storage を呼ぶ場合も同じ。
- 実機で効いているかは、`check_lua` (Lua のマウント、`:160-164`) と、窓の中ほどの `count_local` (`/proc/net/tcp` で宛先 127.0.0.1:ポートの ESTABLISHED を数える、`:166-172`) で確認する。【事実】§5-5。

#### (3) HPA の対象とコンテナごとのしきい値

全アーム共通: `ContainerResource` の cpu、`averageUtilization: 70`、`minReplicas: 1`・`maxReplicas: 12`、`scaleUp`・`scaleDown` の安定化窓 30 秒 (`make_manifests.py:61`、各 hpa yaml の冒頭 12–18 行付近)。**吸収された Deployment には HPA を作らない。DB・キャッシュ・jaeger にも作らない。**

| ファイル | HPA の数 | 同居 Pod の HPA (名前の行 / 見ているコンテナの行。しきい値 70% は各コンテナの 3 行後) |
|---|---|---|
| `hpa-sep.yaml` | 13 (全処理サービス、1 コンテナずつ) | — |
| `hpa-pA.yaml` | 11 | `nginx-thrift` (`:6`): `nginx-thrift` (`:23`)・`user-timeline-service` (`:30`)。`compose-post-service` (`:38`): `compose-post-service` (`:55`)・`post-storage-service` (`:62`) |
| `hpa-pB.yaml` | 11 | `nginx-thrift` (`:6`): `nginx-thrift` (`:23`)・`compose-post-service` (`:30`)。`user-timeline-service` (`:263`): `user-timeline-service` (`:280`)・`post-storage-service` (`:287`) |
| `hpa-pC.yaml` | 12 | `compose-post-service` (`:31`): `compose-post-service` (`:48`)・`user-timeline-service` (`:55`) |
| `hpa-pD.yaml` | 12 | `compose-post-service` (`:31`): `compose-post-service` (`:48`)・`text-service` (`:55`) |
| `hpa-pE.yaml` | 12 | `compose-post-service` (`:31`): `compose-post-service` (`:48`)・`unique-id-service` (`:55`) |

【事実】`hpa-timeline.csv` (計測中の行) で、HPA が実際にあったコンテナの集合が、`plan/arms.json` の `hpa` と 6 アームすべてで一致 (sep 13、pA 11、pB 11、pC 12、pD 12、pE 12 の Deployment)。同居 Pod の HPA は 2 コンテナ分の指標を持つので、**大きい方の使用率で台数が決まる**。

#### (4) 枠 (`plan/frames.csv`) の値

枠 = 08 の基準配合 U400C100・1 台の CPU の 6 サイクル平均 ÷ 1.0 を整数に丸めた値 (`make_manifests.py:13`・`:89`)。基準配合 1 台で使用率 ≒ 100%、HPA の 70% 目標に対して 2 台 (1 台あたり 約 50%) になる設計 (`plan/PLAN-main.md` の表)。**例外: media-frontend は 1 台の CPU がほぼ 0 で式が使えず、マニフェストのまま 20m** (`make_manifests.py:49`)。

| サービス | frames.csv の枠 (requests) | 08 のマニフェスト値 | 元の平均 [m]・sd・n | 備考 |
|---|---|---|---|---|
| nginx-thrift | **2050m** | 912m | 2050.1・41.9・6 | pA・pB のホスト |
| compose-post-service | **146m** | 40m | 145.8・0.6・6 | pA〜pE のホスト (pB は nginx の中) |
| user-timeline-service | **249m** | 66m | 248.6・1.2・6 | |
| post-storage-service | **549m** | 229m | 549.2・1.5・6 | |
| text-service | 87m | 23m | 86.9・0.4・6 | pD のゲスト |
| unique-id-service | 12m | 20m | 11.6・0.1・6 | pE のゲスト |
| home-timeline-service | 44m | 71m | 44.5・0.5・6 | |
| social-graph-service | 23m | 20m | 23.3・0.2・6 | |
| url-shorten-service | 45m | 20m | 45.1・0.2・6 | |
| user-mention-service | 45m | 20m | 44.6・0.3・6 | |
| user-service | 13m | 20m | 12.5・0.1・6 | |
| media-service | 12m | 20m | 11.5・0.1・6 | |
| media-frontend | 20m | 20m | 0.0・0.0・6 | 式を使わずマニフェストのまま |

limits は全部マニフェストのまま (12800m)。DB・キャッシュ・jaeger の requests は 100m のまま (HPA 無し・1 台固定)。同居 Pod のコンテナは、それぞれ自分のサービスの枠を持つ (Pod の合計は §2.1-(1) の表)。**枠は、同居しても分離のときの枠の和になっている** (同居で枠を詰めてはいない)。

#### (5) 組の性格の出所
ρ・g は `../08-rho-sn1/analysis/analysis-rho-sn.csv` の 1 台の値 (【事実】再計算した): nginx ρ 0.1699、post-storage 0.3526、user-timeline 0.5693。Δρ = 0.3994 (nginx と user-timeline)、0.2167 (post-storage と user-timeline)。g = β/ν は compose −0.00166、text −0.00089、unique-id 0.01281 (Δg compose-text 0.00076、compose-unique-id 0.01446)。compose・text・unique-id は U だけの点で CPU がほぼ 0 の「経路外」(β≈0) で、ρ=ν/β は意味を持たない (compose の ρ = −603.8)。

### 2.2 予測と結果の対応 (`plan/PREREG-main.md` §3 の表、14〜24 行)

| 組 | U400C100 (基準) | U800C0 | U800C50 | U0C200 | U200C200 |
|---|---|---|---|---|---|
| nginx+user-timeline (pA)、user-timeline+post-storage (pB)、compose+text (pD)、compose+unique-id (pE) | 引きずらない | 引きずらない | 引きずらない | 引きずらない | 引きずらない |
| compose+post-storage (pA)、nginx+compose (pB)、compose+user-timeline (pC) | 引きずらない | 引きずる (compose 側が +2 台) | 同左 | 引きずる (相手側が +2 台) | 同左 |

分離の基準台数 (予測): U400C100 = 全部 2 台。U800C0・U800C50 = nginx・user-timeline・post-storage が 3 台、compose・text・unique-id が 1 台。U0C200・U200C200 = 逆 (nginx・user-timeline・post-storage が 1 台、compose・text・unique-id が 3 台)。【事実】分離 12 回の最頻値は、この 6 サービス × 5 配合の 30 セルすべてで **12/12 回が予測どおりの同じ台数** (`main-sep-baseline.csv` と独立の再計算が一致)。

### 2.3 `manifests/` (14 ファイル)

| ファイル | 内容 | 誰が使うか |
|---|---|---|
| `base-c2.yaml` (2,128 行) | SN 全体。08 のマニフェストと同じで、**13 処理サービスの requests.cpu だけを枠 (frames.csv) に替えたもの** | `setup_rho.sh:15` (立て直し) |
| `sep-restore.yaml` | 分離に戻すための 6 Deployment (nginx・compose・user-timeline・post-storage・text・unique-id) と 5 Service。`base-c2.yaml` と同じ中身 | `run_coloc2.sh:177` (アームを切り替えるたび) |
| `arm-pA.yaml`〜`arm-pE.yaml` | 同居アームの差分 (同居 Deployment・書き換えた ConfigMap の写し・Lua の ConfigMap・向け直した Service) | `:178` |
| `hpa-sep.yaml`・`hpa-pA.yaml`〜`hpa-pE.yaml` | HPA (§2.1-(3)) | `:202` |
| `k6-job.tmpl.yaml` | k6 の Job の雛形。08 と同一 (sha256 が同じ) | `:106` |

【事実】`base-c2.yaml`・`sep-restore.yaml`・`arm-p*.yaml` のコンテナの requests を `frames.csv` と照合 (13・6・4・4・2・2・2 コンテナ): **不一致 0**。`arms.json` の `frames` と `frames.csv` も 13 個すべて一致。

### 2.4 `plan/` (5 ファイル)

| ファイル | 内容 |
|---|---|
| `LAUNCH.md` | 起動記録 (smoke1・smoke2・smoke2b・smoke2c・smoke3・main1。起動コマンド原文・結果・決定)。**実験の後も追記された**ファイル |
| `PLAN-main.md` | 計画 (設計の表・取る記録・見込み時間・手を加えた点) |
| `PREREG-main.md` | 事前登録 (起動前に固定): 主張の形・予測・損の式・判定・除外・限界 |
| `arms.json` | アームの定義 (吸収される Deployment、同居 Pod のコンテナ、localhost の宛先ポート、HPA の対象、枠)。`run_coloc2.sh`・`check_arm.py`・`coloc_point.py`・`analyze_main.py` が読む |
| `frames.csv` | 枠の表 (§2.1-(4)) |

### 2.5 `data/` (生データ。読み取り専用)

| ファイル | 中身 | 書いたもの |
|---|---|---|
| `run.log` (=`nohup.log`) | 画面出力の全記録 (cmp で同一を確認)。先頭に sha256 一覧 | `:52` の tee |
| `results.csv` | 主データ。1 行 = 1 点 (135 行、91 列)。6 サービスの `<s>_tavg/mode/min/max/where` (s = nginx・compose・utl・pstore・text・uniqid) など | `coloc_point.py:305-307` |
| `results-times.csv` | 時刻の表 (k6 の開始・窓・窓の長さ) | `coloc_point.py:323-328` |
| `replicas-all.csv` | 1 点 × 処理サービスの Deployment (時間平均・最頻・最小・最大・窓の始めの台数・窓内で変化したか)。1,650 行 | `coloc_point.py:308-311` |
| `hpa-timeline.csv` | 15 秒ごとの時系列 (コンテナごとの HPA 使用率・台数・Pending)。196,638 行 | `hpa_sample.py` |
| `cpu-all.csv`・`mem-all.csv` | Deployment × コンテナごとの Pod 数・Pod 間の偏り・絞り・メモリ最大 | `coloc_point.py:312-319` |
| `cpu-raw.csv` | Pod ごとの CPU 累計の生の記録 (約 10 万行) | `coloc_point.py:320-322` |
| `arm-checks.csv` | アーム切り替えと各点の始めの状態確認 (162 行 = switch 27 + point-start 135) | `run_coloc2.sh:156` |
| `replicas-check.csv` | 立て直しごとの全部 1 台・HPA 無しの確認 (729 行 = 27 回 × 27 Deployment) | `:126` |
| `phases.csv`・`restarts.csv`・`memstats.csv` | 段階の時刻表・再起動回数・memcached の統計 | 各関数 |
| `events/` (405) | 点ごとに SuccessfulRescale・FailedScheduling・FailedScheduling-early の 3 本 (135 × 3) | `:205`・`:212` |
| `pods/` (108)・`setup/` (54)・`cpufreq/` (54)・`k6/` (177) | 立て直し・アームごとの Pod 一覧・全オブジェクト yaml (`*-objects.yaml`)・イメージ digest (`*-images.txt`)、立て直しログ、周波数、k6 ログ | 各行 |
| `pf-mc.log` | port-forward のログ | `:86` |

### 2.6 `analysis/` (解析。実験後に手で実行)

| ファイル | 何をするか | 出力 |
|---|---|---|
| `analyze_main.py` (162 行) | 事前登録どおりの解析。分離の基準 (`:60-83`)、同居の組 × 配合 × 回の判定 (`:87-116`)、組 × 配合の集計 (`:122-133`)、参考のコンテナ CPU (`:135-160`) | `main-sep-baseline.csv` (30 行)・`main-pairs.csv` (105 行)・`main-pairs-summary.csv` (35 行)・`main-cpu-weighted.csv` |

【事実】`analyze_main.py` は引数で出力フォルダを受け取り、`arms.json` は同じフォルダの `arms.json` を読む (`:22`)。このコピーでは `arms.json` が `plan/` にあるので、**そのままでは動かない** (コピー先で `plan/arms.json` を `analysis/` に置くか、パスを直す必要がある)。出力 4 つは入っている。

---

## 3. ドライバがマニフェストを上書きするもの

マニフェストに書かれた値が、実験中は別の値になっているもの (または、ドライバが付け外しするもの)。

| # | 何を | マニフェストの値 | 実験中の値 | どの行で |
|---|---|---|---|---|
| ① | **requests (予約枠)** | 08 のマニフェストの値 (nginx 912m・compose 40m …) | **枠の表の値** (nginx 2050m・compose 146m・user-timeline 249m・post-storage 549m ほか、§2.1-(4))。ドライバが上書きするのではなく、**あらかじめ `base-c2.yaml` に埋め込み済み** | `make_manifests.py:100-103` が生成。実機との一致は `check_arm.py:74-88` が毎点検査 (`frames_ok`) |
| ② | **limits** | 12800m | **変更なし** (OB のような limits の上書きは無い) | — |
| ③ | **台数 (replicas)** | 全 Deployment `replicas: 1` | (a) アームを切り替えるとき: ゲストを 0 台、他の処理サービスを 1 台 (`:179-180`)。(b) **各点の前に処理サービスを 1 台に戻す** (`:188`、`START_REPLICAS=1`)。(c) 点の最中は **HPA が台数を決める** (1〜12 台) | `run_coloc2.sh:175-184`・`:186-190` |
| ④ | **HPA** | 無い (マニフェストに含まない) | 各点で `hpa-<アーム>.yaml` を apply (**k6 の起動より前**)。点の前後と切り替え時に全削除。ContainerResource・70%・1〜12 台・安定化窓 30/30 秒 | apply `:202`、削除 `:176`・`:187`・`:217` |
| ⑤ | **同居の構成** | 分離 | `sep-restore.yaml` で分離に戻してから `arm-<アーム>.yaml` を apply。吸収された側の Service の selector・targetPort を向け直し、`service-config.json` の写しと Lua の ConfigMap を差し込む | `:177-178`、内容は §2.1-(2) |
| ⑥ | **立て直し** | — | アームごと (分離はサイクルごと) に namespace を消して作り直す (DB も空になる)。`REBUILD_EACH_ARM` の**既定は 0**、本番は起動コマンドの環境変数で **1** | `:38`・`:243`・`setup_rho.sh:14-15` |
| ⑦ | **k6 の負荷** | 雛形の `__U__` `__C__` `__WARM__` `__MEAS__` | 点の U・C、300、300。`CLOSE_EVERY=20`・k6 Pod の枠 (requests 800m / limits 4000m) は雛形のまま | `:106` の sed、点の名前の分解は `:49` |
| ⑧ | **冷却待ち** | — | 各点の前に CPU 温度 70℃ 以下まで待つ (最長 600 秒) | `:198`、`:96-101` |
| ⑨ | **周波数の固定** | — | ドライバは設定せず、**固定されているかを毎点・毎立て直しで確認するだけ** (外れていれば止める) | `:194`・`:232` |

**上書きしていないもの**: limits、memory の枠、DB・キャッシュ・jaeger の枠 (100m)、probe。

---

## 4. 自分の目で確かめる方法 (チェックリスト)

ログを `LOG` (= `data/run.log`)、CSV を `results.csv` などと呼ぶ。数の期待値は §5 に。

**A. START 行 (ログの 1 行目、`:61` が出力) と sha256 (7〜42 行目)**
- [ ] `phases=[sep coloc] sep_cycles=12 coloc_cycles=3 coloc_arms=[pA pB pC pD pE]`
- [ ] `mixes=[U400C100 U800C0 U0C200 U200C200 U800C50] start_replicas=1 warm=300s meas=300s prefill=150000 prewarm=240s@U400 cool=70℃/600s`
- [ ] **`rebuild_each_arm=1`** (既定は 0 なので、ここが 1 であることが大事)
- [ ] `seed=20261216`、`manifest=…/base-c2.yaml`、`k6=sha256:3d8e5c7f…89796e`、`no_turbo=1`
- [ ] 2〜5 行目が `setup_rho.sh = rho-sn と同一` ほか 4 つ (`!! … は rho-sn と違う` が無い)
- [ ] 7 行目以降の sha256 の行を、**このフォルダのコピーで `sha256sum` して比べる** (§5-3)

**B. アーム切り替え (`---- [coloc cycN] アーム X に切り替え` の直後)**
- [ ] 「アーム確認 [switch] X ×1: OK arm=X n=1 pods=… frames_ok=1 疎通の試行 投稿=… 読み=… (投稿 HTTP 200 / 読み HTTP 200)」(`:157`)。`NG` が無い
- [ ] pA・pB では「Lua の書き換え確認 OK (pA)」(`:164`)。pC・pD・pE は nginx を含まないので出ない
- [ ] 立て直しの行「立て直し (coloc-cN-X): count users=962 followers=37624 index … = true (5 つ) redis … save=[] (3 つ) SETUP OK」(`:227`)

**C. 各点 (`==== [coloc cycN][X] i/5 …` から次の `====` まで)**
- [ ] 「冷却待ち Ns → T℃」(`:101`) の T ≦ 70
- [ ] 「アーム確認 [point-start] X ×1: OK … frames_ok=1 … (投稿 HTTP 200 / 読み HTTP 200)」
- [ ] 「-> U a/b C a/b 回/s 取りこぼし(窓) U=0 C=0 …」(`coloc_point.py:331`)
- [ ] 「台数(窓の時間平均): nginx-thrift:… compose-post-service:… 窓の中で変化: […] 記録 N 個 start_ok=1 frames_ok=1 k6像=1 localhost=1 …」(`coloc_point.py:333`)。**吸収された側のサービスは台数の行に出ない** (ホストの Deployment の台数を見る)
- [ ] 「予約(窓平均)=…コア … status=ok」(status が `ok` でないものは §5-6 に内訳)
- [ ] `!!` が出ていない (本番で出たのは 1 件。§6-1)

**D. CSV で確かめる**
- [ ] `results.csv`: `start_ok`・`frames_ok`・`k6_image_ok` が全部 1
- [ ] `u_dropped_win`・`c_dropped_win` = 0、`u_failed_rate_win`・`c_failed_rate_win` = 0
- [ ] `pending_in_window` = 0、`failedscheduling_events` = 0
- [ ] `localhost_ok`: 同居の点は 1 か 0 (sep は空欄)。0 の点が**負荷の無い経路だけ**であること (§5-5)
- [ ] `<s>_where` 列: 吸収されたサービスの置き場 (ホストの名前) が入る。**ゲストの `<s>_tavg` はホストの値の複写**で、同じ数字が 2 回並ぶ
- [ ] `results-times.csv`: `win_s` = 280、`win_from − k6_meas_from` = 10、`k6_meas_to − win_to` = 10
- [ ] `replicas-check.csv` (`phase,cycle,arm=setup` の行): `ok` が全部 1、`hpa_count` が全部 0
- [ ] `hpa-timeline.csv`: 計測中の同居 Pod の 2 コンテナそれぞれに `hpa_util_pct` が入る。`hpa_current` の最大が 12 に届かない (実測 5)
- [ ] `events/*FailedScheduling*.json` の `items` が空 (載らない Pod が無い)

**E. 全体の数え上げ**
```
grep -c 'RUN_COLOC2 START'     LOG   # 1
grep -c '^DONE'                LOG   # 1  (「DONE (中止)」なら 0 にならない)
grep -c '^################ \['  LOG   # 15 (分離 12 + 同居 3)
grep -c '^---- \['              LOG   # 27 (アーム切り替え)
grep -c '立て直し ('            LOG   # 27
grep -c '^==== \['              LOG   # 135
grep -c 'アーム確認 \[point-start\]' LOG   # 135
grep -c 'status=ok'            LOG   # 67 (残りは partial_pods などの印付き。§5-6)
grep -c '!!'                   LOG   # 1
```

### 4.1 同居に特有の確認
- [ ] `arm-checks.csv` の `result` の `pods=…` の並びに、**吸収された側のサービスが出ていない** (例: pA は `pods=nginx:1,compose:1,home:1,media:1,media:1,social:1,text:1,unique:1,url:1,user:1,user:1` の 11 個で、ゲストの user-timeline・post-storage が無い。`media` 2 つは media-frontend と media-service、`user` 2 つは user-mention と user-service)
- [ ] `data/pods/coloc-cN-X-objects.yaml` に、同居 Pod のコンテナ 2 つが入り、ゲストの Deployment が `replicas: 0`、ゲストの Service の selector が同居ホストを向く (§5-2)
- [ ] ホストの Deployment の `current_replicas` が、同居 Pod の台数。HPA の 2 コンテナの使用率のうち大きい方が決める (`hpa-timeline.csv` で同じ Deployment の 2 行を見る)

---

## 5. 実際に照合した結果

### 5-1. 回数 (ログ `data/run.log` と CSV の数え上げ)

| 項目 | 計画 | 実際 | 一致 |
|---|---|---|---|
| START / DONE | 1 / 1 | 1 (2026-12-18T04:50:30) / 1 (2026-12-19T11:44:52、所要 30.9 時間)。`DONE (中止)` なし | 一致 |
| 点の数 | 135 (分離 60 + 同居 75) | `results.csv` 135 行 (sep 60、coloc 75)、`results-times.csv` 135 行 | 一致 |
| 分離のサイクル | 12 × 5 配合 | cyc 1〜12 が各 5 点 | 一致 |
| 同居のサイクル × アーム | 3 × 5 | 各 (サイクル, アーム) が 5 点 = 15 組 × 5 | 一致 |
| アームの順 (回転) | サイクルごとに 1 つ左へ | cyc1: pA pB pC pD pE / cyc2: pB pC pD pE pA / cyc3: pC pD pE pA pB | 一致 |
| 配合 | 5 | 各 (アーム, 配合) が 3 回 (重複なし)。各 (サイクル, アーム) で 5 配合が 1 回ずつ。配合ごとに 27 点 | 一致 |
| 配合の順番のシャッフル | seed から再現 | `random.Random('20261216-<phase>-<cyc>-<arm>').shuffle` を node で再実装 (`random.seed(1)` の最初の値と一致を確認) し、27 組すべてで記録された順番と**一致** (27/27) | 一致 |
| 立て直し | 27 回 (12 + 15) | `phases.csv` の setup total 27 行 (sep 12・coloc 15)、全部 `rc=0`、所要 108〜112 秒 | 一致 |
| アーム切り替え | 27 回 | `phases.csv` の switch 27 行、全部 `rc=0`。`arm-checks.csv` の switch 27 行 | 一致 |
| 各点の始めの確認 | 135 | `arm-checks.csv` の point-start 135 行。162 行すべて `OK`、`frames_ok=1`、投稿・読みとも HTTP 200 | 一致 |
| 疎通の試行回数 | 少ない | 投稿 最大 7 回、読み 最大 5 回で通過 (`:152-153` の再試行が使われた) | — |
| 事前投稿・温め | 27 回 | fill 27 (`need=150000`)、prewarm 27 (ラベル `U400`、245〜246 秒) | 一致 |
| 取りこぼし (窓) | 0 | `u_dropped_win`・`c_dropped_win` の最大 0。窓の失敗率の最大 0 | 一致 |
| 達成レート | 目標どおり | \|達成 − 目標\| の最大 0.0067 回/s | 一致 |
| `start_ok`・`frames_ok`・`k6_image_ok` | 全部 1 | 135 点すべて 1 | 一致 |
| Pending・FailedScheduling | 0 | `pending_in_window` 全部 0、`failedscheduling_events` 全部 0、`events/*.json` 270 ファイル (FailedScheduling と -early) の items は計 0 件、`hpa-timeline` の `pending_pods`・`pending_ns_total` の最大 0 | 一致 |
| 再起動 | 0 | `restarts.csv` 9,002 行のうち 0 以外は 0 行 | 一致 |
| 窓 | 280 秒、両端 10 秒 | 135 点すべて `win_s` = 280.0、窓の前後の余白 10/10、計測 300 秒 | 一致 |
| k6 の設定 | 300/300、CLOSE_EVERY=20 | 点の k6 ログ 135 本すべて `warmup_s=300`・`measure_s=300`・`close_every=20` | 一致 |
| k6 イメージ | START 行の digest | `k6_image_ok` 135/135 | 一致 |
| イメージ digest | 08 と同じ | `pods/*-images.txt` 全部で、DeathStarBench 本体 `a845266e…`、redis `6bc98f51…`、jaeger `ab6f1a1f…`、media-frontend `27204999…`、memcached `007b9ca5…`、mongo `6efa0520…`、openresty-thrift `6c295fda…` の 7 種類だけ。08 の LAUNCH.md の digest と同じ | 一致 |
| 周波数 | 固定 | `cpufreq/` 54 ファイル (27 × 2) すべて `no_turbo=1`。測定中の周波数 1.389〜1.775 GHz | 一致 |
| 温度・冷却 | 70℃ 以下 | 開始時 最高 48℃、窓内 最高 57℃、冷却待ちは 133 点が 0 秒・2 点が 1 秒 | 一致 |
| HPA の上限 12 台 | 届かない | 点の間の全記録で `hpa_current` の最大 5 台 (組の 6 サービスの窓内の最大台数は 4 台) | 一致 |
| 予約枠 (窓平均) | — | 最大 10.683 コア | — |
| 投稿の最大 | — | 480,418 件 | — |
| memcached | 追い出し 0 | `memstats.csv` 270 行で evictions の最大 0、使用量の最大 644.5MB (枠 1024MB) | 一致 |

### 5-2. アームごとの構成・枠の照合 (実機の記録と arms.json)

【事実】`data/pods/` の `*-objects.yaml` (切り替え直後に `kubectl get deploy,svc,cm -o yaml` で保存した実機の状態) 27 ファイル (分離 12 + 同居 15) を読み、次を確かめた。**不一致 0**。

- 13 処理サービスの Deployment の `replicas` が、ゲストは 0、それ以外は 1。
- 同居ホストの Pod のコンテナの並びが `arms.json` の `pods` どおり (例: pA の nginx-thrift Deployment = nginx-thrift + user-timeline-service、compose-post-service Deployment = compose-post-service + post-storage-service)。
- 全コンテナの requests が `frames.csv` どおり (ゲストの Deployment が持つ元の定義も同じ値)。
- ゲストの Service の selector が `arms.json` のホスト、targetPort が 9090 (Lua の組) または 9091 (C++ の組)。
- 同居アームの ConfigMap (3 サイクル × 5 アーム = 15 ファイル): 呼ぶ側の写しに `"addr": "127.0.0.1"` と `"port": 9091` があり、ゲストの写しも自分の待ち受けポートが 9091 (pA: `compose-post-service-c2pa` / `post-storage-service-c2pa`、pB: `user-timeline-service-c2pb` / `post-storage-service-c2pb`、pC: `…-c2pc`、pD: `…-c2pd`、pE: `…-c2pe`)。3 サイクルとも同じ内容。
- `arm-checks.csv` の `frames_ok=1` は 162 行すべて。

### 5-3. ファイルの sha の照合 (run.log の先頭の sha256 とこのフォルダのコピー)

`data/run.log` の 7〜42 行目 (6 行目は見出し) に、起動時のファイル 36 個の sha256 がある (`:63-64` が出力)。コピーの `scripts/`・`manifests/`・`plan/`・`analysis/` と照合した。

| 結果 | 数 | 内訳 |
|---|---|---|
| **一致** | **27** | `run_coloc2.sh`・`check_arm.py`・`coloc_point.py`・`hpa_sample.py`・`make_manifests.py`・`memstats.py`・`setup_rho.sh`・`rho.js`、`arm-pA`〜`pE`・`hpa-pA`〜`pE`・`hpa-sep`・`base-c2`・`sep-restore`・`k6-job.tmpl` の yaml、`arms.json`・`frames.csv`、`PLAN-main.md`・`PREREG-main.md`・`analyze_main.py`。**改行コードの変換は不要** (全部そのまま一致) |
| 不一致 | 1 | `plan/LAUNCH.md`。**起動の後も追記された記録だから**で想定内 (sha は 12-18 04:50 時点の版。本文は main1 の結果まで書き足してある)。CRLF に変えても一致せず |
| コピーに無い | 8 | smoke 用: `PLAN-smoke1.md`・`PLAN-smoke2.md`・`PLAN-smoke3.md`、`smoke2_table.py`・`smoke3_table.py`、`smoke2-summary.csv`・`smoke3-pairs.csv`・`smoke3-summary.csv` (SN/README.md に「smoke 用は入れていない」とある) |

つまり、**実験を動かしたスクリプト・マニフェスト・事前登録・解析スクリプトのコピーは、実験時の版と完全に同じ** (【事実】)。08 と共通の 4 ファイル (`rho.js`・`setup_rho.sh`・`memstats.py`・`k6-job.tmpl.yaml`) は、08 のコピーとも同一。`PREREG-main.md` の指紋 `4b0827fd…`・`analyze_main.py` の `e9a1cc8d…`・`PLAN-main.md` の `96a773c7…` は LAUNCH.md の記載とも一致。

### 5-4. 事前登録の予測と結果 (analyze_main.py の再実装との突き合わせ)

【事実】`analyze_main.py` の判定 (`:39-56` の除外、`:60-83` の分離の基準、`:87-116` の同居の判定) を node で書き直し、`data/results.csv` から計算し直して、`analysis/` の出力と比べた。

| 項目 | 結果 |
|---|---|
| 除外に当たる点 (取りこぼし >1%・失敗率 >1%・start_ok≠1・frames_ok≠1・Pending・再起動・負荷のある経路の localhost 0 本) | 分離 0・同居 0 (= **除外 0**) |
| 分離の基準 (`main-sep-baseline.csv` 30 行) | 台数の平均・n・最頻値が**全行一致** |
| 同居の判定 (105 観測 = 7 組 × 5 配合 × 3 回) | 有効 **104**、議論の余地あり **1**、除外 0。**予測どおり 104/104**。`main-pairs.csv` と全 105 行で区分・引きずり・損が一致 |
| 議論の余地あり 1 件 | pA の 3 回目 U800C0 の compose+post-storage (同居 Pod が窓の中で 3 → 2 台に一時減、時間平均 2.889、最頻 3、損 [台] 1.778)。LAUNCH.md の記述と同じ |

引きずりあり (最頻値が分離より多い) は、**3 つの経路違いの組 (compose+post-storage・nginx+compose・compose+user-timeline) × 基準以外の 4 配合 × 3 回 = 36 観測すべて**。引きずりなしは残り 69 観測すべて。損 [台] の平均 (1 組 1 配合あたり):

| 組 | 基準 U400C100 | U800C0 | U800C50 | U0C200 | U200C200 |
|---|---|---|---|---|---|
| compose+post-storage (pA) | 0.000 | 1.926 | 2.000 | 2.000 | 2.000 |
| nginx+compose (pB) | 0.000 | 2.000 | 2.000 | 2.000 | 2.000 |
| compose+user-timeline (pC) | 0.000 | 2.000 | 2.000 | 2.000 | 2.000 |
| 引きずらない 4 組 (pA nginx+utl、pB utl+pstore、pD、pE) | 0.000 | 0.000 | 0.000 | 0.000 / pE −0.082 | 0.000 / pD −0.014 / pE −0.045 |

損 [m] (参考、3 回平均): compose+post-storage は U800C0 266・U800C50 292・U0C200/U200C200 1098、nginx+compose は U800C0/U800C50 292・U0C200/U200C200 4100、compose+user-timeline は U800C0/U800C50 292・U0C200/U200C200 498。PREREG の予測表 (+292・+1098・+4100・+498 m) と同じ。
pD・pE の小さな負の損 (−0.014〜−0.082 台) は、分離側で text・unique-id の台数が窓の中で 3 台を少し超えて揺れた分 (分離 12 回平均: unique-id U0C200 3.082 (sd 0.105)・U200C200 3.045 (sd 0.086)、text U200C200 3.014 (sd 0.048))。LAUNCH.md の記述と一致。
**分離 12 回の最頻値のばらつきは 0** (30 セルすべて 12/12)。ただし**時間平均の台数の sd は 0 ではない**セルが 3 つある (上の text・unique-id の 3 セル)。LAUNCH.md の「sd 0」はこの 3 セルを除く話。

### 5-5. localhost・Lua の確認

【事実】`results.csv` の `localhost_conns` (窓の中ほどの `/proc/net/tcp` の ESTABLISHED の本数):
- `localhost_ok` = 1 が 66 点、**0 が 9 点**、空欄 (sep) が 60 点。status の `localhost_not_seen` も 9 点で一致。
- 0 の 9 点は、すべて**負荷の無い経路**の接続数が 0 だった点: pA U0C200 ×3 (nginx→user-timeline、U=0)、pB U800C0 ×3 (nginx→compose、C=0)、pC U800C0 ×2 (compose→user-timeline、C=0)、pB U0C200 ×1 (user-timeline→post-storage、U=0)。**負荷のある経路で 0 本の点は無い**。事前登録の除外 (`PREREG-main.md` §6、41 行〜) には当たらない。
- 負荷のある経路の接続数の例: pA nginx→user-timeline が U400C100 で 36〜41 本・U800C0 で 60〜75 本、pB nginx→compose が U0C200 で 49〜53 本、pD compose→text が U200C200 で 4〜6 本、pE compose→unique-id が U0C200 で 3 本。
- Lua の書き換え確認 (`:164`) は pA ×3・pB ×3 の 6 回すべて OK。

### 5-6. status の内訳 (135 点)

【事実】`point_status`: `ok` が 67 点。残り 68 点は印付きだが、いずれも中止や除外の条件ではない。内訳 (重なりあり): `partial_pods` (窓の途中で生まれた/消えた Pod があった) 61 点、`localhost_not_seen` 9 点 (§5-5)、`invalid_pods` 8 点 (CPU の記録が 2 個未満の Pod、窓の始めに消えた Pod など)、`mode_tie` 3 点 (sep cyc10 U200C200 の user-mention・coloc cyc1 pA U200C200 の social-graph・coloc cyc3 pC U200C200 の user-service。いずれも組の外の小さいサービス)、`prom_node_failed;prom_cpu_failed` 1 点 (§6-1)。
窓の中で台数が変わった点 (`replicas_changed_in_window` が空でない) は 47 点。変わったサービスは **小さい枠のサービスが中心** (unique-id 17 点・user-mention 23 点・url-shorten 11 点・home-timeline 10 点・media-service 9 点・social-graph 7 点・user-service 6 点・text 2 点)。**組に入っているサービス (nginx・compose・user-timeline・post-storage) が窓の中で変わったのは 1 点だけ** (compose、上の議論の余地あり)。

---

## 6. 気になる点

1. **`order` が 31・32 になった点がある**。pA の 1 回目 (coloc cyc1) の 3 点目 U800C50 で `promq` (Prometheus 問い合わせ用の Pod) が Running にならず (`run.log` の `!! promq が Running にならない`、本番の `!!` はこれ 1 件)、その点の**ノード CPU・softirq・コンテナ CPU が欠測** (`prom_node_failed;prom_cpu_failed`、台数は hpa-timeline から取れているので有効)。同時に、次の 2 点の番号が 4・5 ではなく **31・32** と記録された (`==== [coloc cyc1][pA] 31/5 U200C200` など、`results.csv` の `order` 列)。原因は `ensure_promq` の `for i in $(seq 1 30)` (`:82`) が、呼び出し元 `run_cycle` のローカル変数 `i` (`:240`・`:251`) を書き換えたこと (bash の変数は呼び出し先からも見えるため)。**解析は (phase, cycle, arm, mix) で見るので影響なし** (`order` を使わない)。時系列のラベルと結果の `order` は同じ値 31・32 で食い違わない。promq が止まった理由は未確認。
2. **同居 Pod の台数は「ホストの Deployment の台数」だけが意味を持つ**。`results.csv` では、ゲストの `<s>_tavg` はホストの値の複写 (全 75 点・6 サービスで不一致 0 を確認)。同じ数字が 2 回並ぶので、足し合わせないこと (解析は `analyze_main.py:106` でホスト側だけを使う)。
3. **窓の中で台数が変わった点が 47/135**。台数は窓内で一定ではない (解析は最頻値と時間平均を使う)。組のサービスが変わったのは 1 点 (議論の余地あり 1 件)。
4. **PREREG の「Δρ 0.216」は、生の値では 0.2167 (= 0.217)**。`PREREG-main.md:7` は丸めた ρ (0.569 − 0.353) から計算したと思われる (【推測】)。実害なし。
5. **pE の「Δg 0.0145 = 投稿だけで動く組の中で最大」の比較対象が資料に無い** (`plan/LAUNCH.md` 12/17)。`analysis-rho-sn.csv` の g では、compose と social-graph の差 (0.0171) のほうが大きい。「affinity のある組の中で」の意味かもしれない (【推測】。affinity の表はこのフォルダに無く未確認)。
6. **本番に入っていないもの** (`plan/LAUNCH.md`・`PLAN-main.md`): 「Δρ が小さい組を加える」(12/17 のタスク)、同居の後の分離 (時間のずれの確認)、Δρ の段階を見る配合 (U600C50 など)、ノード CPU・softirq の生カウンタ保存。
7. **HPA は k6 の起動の前に作られる** (`:202` → `:207`)。OB の `bundle-vs-loss2.sh` (「k6 開始の直後」に作る) と順序が違う。差は数秒〜十数秒で、慣らし 300 秒の中に収まる (【推測】影響は小さい)。台数の判定は k6 開始の 30 秒前〜15 秒後の記録で全処理サービスが 1 台かどうかを見る (`start_ok`、全点 1)。
8. **コメントが古い箇所**: `run_coloc2.sh:16` の「COLOC_ARMS="pA pB pC"」(実際の既定は 5 アーム、`:25`)、`:3-4` の「3 つの同居アーム」「5 組」、`check_arm.py:4` の「arm (sep | pA | pB | pC)」。コードの動作には関係しない。
9. **REBUILD_EACH_ARM の既定は 0** (`:38`)。本番が 1 なのは起動コマンド (`plan/LAUNCH.md` の原文) と START 行の `rebuild_each_arm=1` による。スクリプトだけ見て「同居もアームごとに立て直す」と思わないこと。
10. **事前投稿の k6 ログが上書きされている**: `data/k6/` の fill ログは 15 本 (分離 12 + 同居 3) だけ。同居では 1 サイクル内の 5 アームが同じ名前 `coloc-cN-fill1.log` に書くため (`:118` の名前にアームが入らない)、12 本は後のアームで上書き。ただし `run.log` に各回の `投入 1: … need=150000 {…}` が 27 回ぶん残り、`phases.csv` にも 27 行ある。
11. **投稿数の増え方が k6 の送った数と食い違う点が 3 つ** (135 点中 C>0 の 108 点で比べた): sep cyc8 U400C100 (−1)・coloc cyc1 pE U800C50 (−1) は、k6 のログで投稿の失敗が 1 件 (`c_failed_rate_all` = 1/60001・1/30001) あった点。**coloc cyc1 pD U200C200 は −21 件** (k6 は 120,001 件送ったが DB の増加は 119,980 件。失敗率は 0)。原因は未確認 (【推測】窓の外での書き込み遅れか、数え取りの時刻のずれ)。台数の判定には影響しない。
12. **コピーが実行できない**: `analyze_main.py` は同じフォルダの `arms.json` を読む前提 (§2.6)。`setup_rho.sh:21` は外部の `../sn_init_graph.py` を呼ぶ。`run_coloc2.sh` は自分と同じ場所から `base-c2.yaml`・`arm-*.yaml`・`k6-job.tmpl.yaml` などを読む前提で、コピーでは `manifests/`・`plan/` に分かれている。`make_manifests.py` は 08 の結果をデスクトップのパスから読む (`:41-44`)。
13. **limits 12800m が全コンテナ**: 同居 Pod の limits の合計は 25.6 コア (2 コンテナ) で、ノード (16 論理 CPU、`cpufreq/` の cpu0〜cpu15) を超える。K8s のスケジューリングは requests だけで決まるので Pending は起きていない (§5-1)。【事実】`cpu-all.csv` 3,752 行の `throttle_pct_max` の最大は 0 (絞りは一度も観測されていない)。
14. **ρ の向きに注意**: 08 と同じく ρ = ν/β = 投稿 ÷ 閲覧。Δρ の値 (0.399・0.217) もこの向き。
15. **枠の丸め**: `frames.csv` の unique-id の元の平均は 11.6 (Python の丸め)。08 の 6 値 (11.6 が 3 つ・11.7 が 3 つ) の平均はちょうど 11.65 で、丸め方で 11.6 にも 11.7 にもなる境目。枠は 12m で変わらない。

## 7. 確認できなかったこと

- 外部の `sn_init_graph.py`・`cpufreq.sh`、smoke 用ファイル (§5-3 の 8 つ) の中身
- `analyze_main.py` の「参考」の出力 `main-cpu-weighted.csv` (コンテナ CPU を Pod の在窓時間で重み付けしたもの) の再計算
- pD・pE の affinity (28.0 MB・4.5 MB) の出所 (LAUNCH.md の記述を読んだだけ)
- `LAUNCH.md` の smoke 各回の結果の記述 (本番の数字だけ照合した)
- 分離 12 回の時間平均の sd・損 [m] の再計算は、主要な組と配合で一致を確認したが、`main-pairs-summary.csv` の全 35 行の各列は逐一は見ていない (105 行の `main-pairs.csv` は全行一致)
- 実験時の promq が止まった理由 (§6-1)
- 照合に使った node の一時スクリプト (スクラッチパッド上。再実行したければ、この GUIDE の §5 の手順で作り直す)
