# coloc-sn2 smoke1 の計画 (2026-12-16 作成、起動前)

ユーザ「配合は先ほどの5つ？で大丈夫なので、一度長めのスモークをとってみてほしい」(2026-12-16)。本番 (分離 12 + 同居 3 サイクル) と同じ設定で、分離 1 サイクル + 同居 1 サイクルだけ回す。

## 1. 問い (本番)
SN で、ρ の差・経路の違いが異なる 5 組を同居させたとき、HPA の台数がどう引きずられるか (OB pdist-k3 の SN 版)。
スモークの目的は、本番の設定で全アーム・全配合が最後まで回るか、取るべき記録が全部取れるかを確かめること。結果の数値で主張はしない。

## 2. 設計 (決定と出所)
| 項目 | 値 | 出所 |
|---|---|---|
| 組 | nginx+user-timeline / post-storage+user-timeline / compose+post-storage / compose+nginx / compose+user-timeline | 12/15 ユーザ確定 (affinity が 0 でない 5 組) |
| アーム | sep / pA (nginx+utl・compose+pstore) / pB (nginx+compose・utl+pstore) / pC (compose+utl) | **私の仮置き** (サービスが重ならない組を 1 アームに。OB pairsP1b などと同じ形)。ユーザ未確定 |
| 配合 | U400C100 (基準) / U800C50 / U400C50 / U400C200 / U200C100 | 12/16 ユーザ「先ほどの5つで大丈夫」 |
| 枠 | 処理サービス 13 個 = rho-sn1 の U400C100・1 台の平均 ÷ 1.0 (基準で 2 台)。`frames.csv` | 12/16 ユーザ (基準 2 台) |
| HPA | 処理サービス 13 個すべて、コンテナ別 70%、min 1 / max 12、様子見 30/30 s | 12/16 ユーザ「付ける方向で」、値は OB pdist-k3 3 回目 |
| 1 台固定 | DB・キャッシュ・jaeger (14 個)、枠はマニフェストのまま | OB の redis-cart と同じ扱い |
| 同居の中の呼び出し | 127.0.0.1。ぶつかる側は 9091 で待ち受け、Service は 9090 → targetPort 9091 | 12/16 ユーザ「ローカルホスト経由で」「この案ですすめて」 |
| 慣らし / 計測 | 300 s / 300 s、集計は内側 280 s | 12/16 ユーザ (OB に合わせる) |
| 開始台数 | 1 (点ごとに戻す) | OB と同じ |
| 順番 | 分離のサイクルを先にすべて、その後に同居。同居アームの順はサイクルごとに回転、配合はシャッフル | 12/16 ユーザ「先に分離で」 |
| 冷却待ち | 各点の前に CPU 70℃ 以下 (最長 600 s)、点の後の休みなし | 12/16 ユーザ |
| k6 | rho.js (CLOSE_EVERY=20、digest 固定)、立て直しごとに投稿 15 万件 + 読み 240 s で温める | rho-sn1・coloc-sn1 と同じ |
| 周波数 | 固定 (no_turbo=1) | 11/17 から |

## 3. 取る記録 (OB bundle-vs-loss2.sh の全指標 + SN の分)
- results.csv (1 点 1 行): 到達率・取りこぼし (窓 / 全体)・失敗率 (窓 / 全体)・遅延 p50/p95/p99/最大 (U・C 別)、4 サービスの台数 (時間平均・最頻・最小・最大・置き場所)、全処理サービスの台数、窓の始めの台数、窓の中で台数が変わった Deployment、予約枠 (区間の CPU 秒・窓平均・終わりの瞬間値)、Pending の枠、1 コアあたりの処理量、4 サービスの CPU、ノード CPU 秒、softirq CPU 秒、k6 CPU 秒、周波数、最高温度、冷却待ちの秒数と開始時の温度、start_ok、frames_ok、k6 イメージの一致、localhost の接続数、Pending・FailedScheduling、投稿数の前後。
- replicas-all.csv / cpu-all.csv (Pod 間の偏り = 最大 ÷ 平均、絞りの割合の Pod 最大) / cpu-raw.csv / results-times.csv / hpa-timeline.csv (15 秒ごと、全 Deployment × コンテナ、namespace の予約) / events/ / arm-checks.csv / replicas-check.csv / restarts.csv / memstats.csv / phases.csv / cpufreq/ / pods/ / k6/ / setup/ / run.log。
- 当てはまらない OB の項目: gRPC の振り分け (SN は Thrift)、readiness プローブの時間 (SN のマニフェストにプローブが無い)。購入・閲覧別の遅延は U・C 別で取る。

## 4. スモークで確かめること
1. 20 点 (分離 5 + 同居 15) が中止なしで最後まで回る。
2. 各アームで、Lua の書き換えが効き (check_lua)、localhost の接続が計測中に 0 本でない (localhost_ok=1)。
3. 枠検査 (frames_ok)・start_ok・k6 イメージがすべて 1。
4. 取りこぼし (窓) 1% 超・失敗 1% 超・Pending・載らない Pod が無い (あれば記録して報告)。ノードの予約の最大が 16 コアに収まるか。
5. 台数が見込み (分離・基準 U400C100 で 13 サービスとも 2 台付近) とかけ離れていないか。小さい枠 (12〜13m) のサービスが揺れないか。
6. compose-post (nginx → 裏の接続の溜め置き) の Pod 間の偏り (cpu-all.csv の pod_max_over_mean)。

## 5. 時間の見込み
1 点 ≈ 慣らし + 計測 600 s + 準備・冷却 1〜2 分 ≈ 12 分、20 点 ≈ 4 時間、立て直し 2 回 (各 約 25 分、投入と温めを含む) ≈ 50 分。計 約 5 時間。

## 6. 手を加えたところ (報告用)
- 枠: rho-sn1 の平均を整数 m に丸めた。media-frontend は 1 台の CPU が 0.0m なので式を使わずマニフェストの 20m のまま。
- nginx の Lua 2 ファイル (wrk2-api の user-timeline/read.lua・post/compose.lua) の宛先を同居アームでだけ書き換えた (DSB のコードへの変更。分離アームは元のまま)。
- 吸収されたサービスの台数の列には同居 Pod の Deployment の台数を入れる。
