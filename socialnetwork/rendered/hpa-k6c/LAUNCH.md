# SN HPA 確認 4 回目: k6 → nginx を OB と同じ CLOSE_EVERY=20 で (2026-11-26 準備、ユーザ指示「snでもCLOSE_EVERY=20 をしてほしい」)
状態: **準備のみ・未実行** (起動はユーザ)。hpa-k6b (毎回張り直し) との違いは k6 の接続の扱いだけ:
VU ごとに要求 20 回に 1 回 `Connection: close` (OB の km2/experiments/k6/checkout.js と同じ規則)。300 回/s 一定 10 分、HPA は ../sn-hpa-cpu60.yaml の 12 個 (CPU 60%、1–5 台)。

## 手順 (rendered/ で実行)
0. 周波数の確認: `bash ~/ダウンロード/msa/km2/experiments/shared/cpufreq.sh status`
1. SN を立てる (11/26 時点で sn-test は無い。約 11 分):
   `kubectl create namespace sn-test && kubectl apply -n sn-test -f sn-test.yaml`
2. 社会グラフを**全部**入れる (前回は 37,624 本中 21,232 本で中断 → フォロワー 0 のユーザの投稿が 500 になる。約 35 本/s で 20 分弱):
   `kubectl port-forward -n sn-test svc/nginx-thrift 8080:8080 &`
   `python3 sn_init_graph.py ~/ダウンロード/DeathStarBench/socialNetwork http://localhost:8080 socfb-Reed98`
   件数は MongoDB で数える (register の 200 は成功の証拠にならない)。
3. HPA: `kubectl apply -n sn-test -f sn-hpa-cpu60.yaml`
4. 負荷 (hpa-k6c/ で):
   `kubectl create configmap k6-mixed -n sn-test --from-file=mixed.js`
   `nohup ./watch.sh ./hpa-timeline.csv 1080 &`
   `kubectl apply -n sn-test -f k6-job.yaml`
   ログ: `kubectl logs -n sn-test job/k6mixed > k6.log`

## 見るもの
- nginx-thrift の Pod 別 CPU の偏り (最大÷平均)。hpa-k6b は 1.33、hpa-test (使い回し) は 2 台目 0m。
- nginx の 1 回あたり CPU (合計 CPU ÷ 到達回/s)。hpa-k6b は約 6.6 ms/回 (推定)。
- 到達回/s と取りこぼし。

## 起動の記録 (2026-12-01、ユーザ指示「１の続きをしよう」→ 決定「1 消す / 2 一旦そのまま / 3 周波数は固定で / コマンドは打って」)
- 決定: exp の OB Pod は消す、nginx の枠 100m のまま、**周波数は固定** (前回までの SN 3 回 = 11/14–16 は固定前なので、この点は hpa-k6b と条件が違う)、コマンドは Claude が打つ。
- 16:03:42 `kubectl delete hpa --all -n exp; kubectl delete deploy --all -n exp; kubectl delete job k6load -n exp --ignore-not-found; kubectl delete pod -n exp --field-selector=status.phase==Succeeded` → exp は空 (promq Pod も消えた)。
- 16:03:56 `kubectl create namespace sn-test && kubectl apply -n sn-test -f sn-test.yaml` (rendered/ で)。
- 周波数の固定 `sudo bash ~/ダウンロード/msa/km2/experiments/shared/cpufreq.sh pin` はパスワードが要るのでユーザが打つ (未)。

## 結果
(未実行)
- 16:06:18 SN の 27 Pod すべて Ready (再起動 0)。
- 16:07 頃 `kubectl port-forward -n sn-test svc/nginx-thrift 8080:8080 &` → `python3 sn_init_graph.py ~/ダウンロード/DeathStarBench/socialNetwork http://localhost:8080 socfb-Reed98` (並列 20 既定、DB は空から、testuser1 は作らない)。ログ `hpa-k6c/init-graph.log`。
- 16:10:19 周波数を固定 (`sudo bash ~/ダウンロード/msa/km2/experiments/shared/cpufreq.sh pin`、ユーザ指示「固定もしてよい」、パスワードはユーザが渡した・どこにも書かない)。no_turbo=1、P 2100 / E 1500。
- 16:19:03 グラフ投入が終了 (register 200 × 962、follow 200 × 37,624、exit 0)。
- **16:19:15 Claude の失敗**: 件数の確認で social-graph-mongodb の中で mongo シェルから全文書を走査 (forEach) したところ、コンテナのメモリ上限 128Mi を超えて mongod が OOMKilled → 再起動。永続ボリュームが無いので social-graph の中身が 0 件に消えた (user DB は 962 件残存)。→ 状態が中途半端なので 16:19:50 に `kubectl delete namespace sn-test` で全部消し、16:20:28 に `kubectl create namespace sn-test && kubectl apply -n sn-test -f sn-test.yaml` で立て直し → グラフを入れ直す。**今後の件数確認はサーバ側の集計 (aggregate) で、シェルに全文書を読み込まない。**
- 16:22:21 27 Pod Ready。16:22 頃 グラフ投入をやり直し (同じコマンド、ログ `hpa-k6c/init-graph.log` を上書き)。
- 16:33:04 2 回目のグラフ投入が終了 (register 200 × 962、follow 200 × 37,624)。user DB = 962 件。
- **16:33:15 2 回目の OOMKilled**: 確認前の `kubectl top` で social-graph-mongodb は **120Mi / 上限 128Mi** (グラフを全部入れただけでほぼ満杯)。サーバ側集計 (aggregate) でも上限を超えて再起動 → social-graph は再び 0 件。**グラフを全部入れると、この DB はメモリ上限ぎりぎりで、負荷中にも落ちる見込みが高い** (前回までは 21,232 本までしか入れていなかった)。ここで止めてユーザ判断待ち (上限を上げるか)。
- 12/02 ユーザ決定「メモリの容量はマシンに余裕があるよね？余裕を見越した量の3倍は用意しておいて良い」。マシンは 30 GiB 中 約 23 GiB 空き。見積もり: social-graph-mongodb は全グラフで 128Mi を超えた → 余裕込みの必要量を 256Mi とし、その 3 倍 = **768Mi**。DB 系 9 個 (mongodb 6・redis 3) の requests = limits を 128Mi → 768Mi にした `rendered/sn-test-mem768.yaml` を作成 (元の sn-test.yaml は変えない。差分はメモリの 18 行だけ。合計 +5.6 GiB)。memcached (自前で 64 MB 上限) と処理サービスは 128Mi のまま。**CPU の枠は変えていない**。
- 15:18:28 `kubectl delete namespace sn-test` → 15:19:07 `kubectl create namespace sn-test && kubectl apply -n sn-test -f sn-test-mem768.yaml` → 15:20:58 27 Pod Ready (再起動 0)。続けてグラフ投入 (3 回目、同じコマンド)。
- 15:35 3 回目の投入が 14 分進まないことに気づく。原因: 12/01 の port-forward (消した namespace の Pod 宛て) が 8080 を握ったまま残っており、新しい port-forward が起動できず、投入スクリプトは古い転送に送ってタイムアウトし続けていた (user DB 0 件 = 何も入っていない)。古い port-forward と投入スクリプトを止め、port-forward を張り直して (curl 200 を確認) 15:37 頃に投入をやり直し (4 回目)。
- 15:47:07 4 回目の投入が終了 (register 200 × 962、follow 200 × 37,624、exit 0)。**MongoDB で確認**: user 962 件、social-graph 962 文書・followers 計 37,624・followees 計 37,624 (= 重複なし無向辺 18,812 × 2 と一致)・フォロワー 0 のユーザ 0 人。social-graph-mongodb のメモリ 122Mi / 上限 768Mi、全 Pod 再起動 0。次 = 手順 3 (HPA)、ユーザの確認待ち。
- **12/02 本番起動 (ユーザ「進めて」)**: 15:59:52 `kubectl apply -n sn-test -f sn-hpa-cpu60.yaml` (12 個) → `kubectl create configmap k6-mixed -n sn-test --from-file=mixed.js` → `nohup ./watch.sh ./hpa-timeline.csv 1080 &` → 16:00:13 `kubectl apply -n sn-test -f k6-job.yaml`。k6 Pod の env CLOSE_EVERY=20 を確認、イメージ grafana/k6@sha256:3d8e5c7f… (OB の mix-cpu5/6 と同じ digest)。周波数固定、DB メモリ 768Mi (`sn-test-mem768.yaml`)、nginx 100m。
- 16:10:40 k6 Job 完了 (Complete)。ログ `hpa-k6c/k6.log`、台数の時系列 `hpa-k6c/hpa-timeline.csv`。

## 結果 (2026-12-02 記入)
- 到達 **117.2 回/s** (目標 300)、71,426 回、失敗 139 (0.19%)、取りこぼし 108,574、遅延 中央値 0.49 s / p90 10.4 s / 最大 60 s。hpa-k6b (毎回張り直し、周波数非固定) は 57.1 回/s・失敗 0.75%・p90 24 s。
- HPA: nginx-thrift 1→2 (16:00:54)→3 (16:02:56)→4 (16:03:57)→5 (16:05:44、上限)、post-storage-service 1→2 (16:05:29)→3 (16:08:17)。他は 1 台。
- Pod 別 CPU (16:08–16:10、Prometheus の rate 2 分): nginx 5 台 = 100/100/99/80/74m、**最大÷平均 1.10** (hpa-k6b は同じ式で再計算して 100/84/71/65/55m・1.33 と一致)、絞られた割合 100/100/100/90/89%。nginx 合計 452m ÷ 117 回/s ≈ **3.9 ms/回** (hpa-k6b 6.6 ms/回、どちらも全体平均の回/s で割った推定)。
- 読み: 偏りはほぼ消え、5 台とも枠 100m に張り付いて絞られている = **律速は nginx の枠 100m × HPA 上限 5 台 (合計 500m)**。1 回あたりの nginx CPU は張り直しを減らして約 4 割減 (周波数は今回のほうが遅いので、差は控えめに見ても残る)。
