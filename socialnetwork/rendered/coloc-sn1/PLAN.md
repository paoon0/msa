# coloc-sn1 計画: 読みで呼ばれないサービスと、両方で呼ばれるサービスを同居させたときの損 (2026-12-14 作成)

ユーザ指示: 「U では呼ばれないサービスと、両方から呼ばれるサービスを同居させてみて、どれくらいの損が出るかを実験してみてもいい」→「これやってみよう。規模は 3 時間くらいの簡単なものでいい。」
**この計画は実験を始める前に書いた。** 実験を走らせるのはユーザ。

## 1. 問い

「経路が違う組 (Δρ = ∞ とする組) は、同居すると HPA で損が出るか。損の向き (どちらが引きずられるか) は配合で入れ替わるか。」

- 組: **nginx-thrift (読みと投稿の両方で呼ばれる、ρ 0.17) + compose-post-service (投稿だけ、ρ = ∞)**
- 選んだ理由: 経路が違う組の代表で、ポートが衝突しない (nginx 8080 / compose 9090)。compose を呼ぶのは nginx だけ。

- **2 組目の追加 (2026-12-14、ユーザ「nginxとhome-timeline-serviceとのペアもやろう」、実験前)**: **nginx-thrift + home-timeline-service** (home-timeline は H と C で呼ばれるが、この実験の負荷 U/C では投稿だけ = ρ = ∞)。ポートは nginx 8080 / home-timeline 9090 で衝突しない。home-timeline を呼ぶのは compose-post (WriteHomeTimeline) だけ (この負荷では H を流さないので nginx からは呼ばれない)。

## 2. アーム

**2 組目の追加後のアーム (この節の下の説明より優先)**: 3 アーム。
- **sep**: nginx・compose・home-timeline の 3 つとも別々、HPA 3 つ (共通の基準)。
- **coloc-compose**: nginx+compose 同居 (HPA 1 つ・コンテナ別 2 本) + home-timeline は単独 HPA。
- **coloc-htl**: nginx+home-timeline 同居 (HPA 1 つ・コンテナ別 2 本) + compose は単独 HPA。Service `home-timeline-service` の宛先を同居 Pod に向ける。
- home-timeline の枠 = 1 台・U400C100 の CPU ÷ 1.5 = **30 m**。HPA はすべてのアームで nginx・compose・home-timeline の 3 つにかかる (同居分はまとめて 1 つ)。



- **分離 (sep)**: 今までどおり別々の Deployment。HPA を 2 つ。
- **同居 (coloc)**: nginx-thrift の Pod に compose-post-service のコンテナを足し、compose-post-service の Deployment は 0 台。Service `compose-post-service` の宛先を同居 Pod に向ける (名前のまま、通信は ClusterIP 経由。localhost には変えない = 損の検証が目的で、通信の得は見ない)。HPA は 1 つで、コンテナ別の指標を 2 本 (大きい方で台数が決まる)。

## 3. 固定する条件

- 枠 (requests) = 基準の配合 U400C100 で 3 台になる枠 = rho-sn1 の 1 台・U400C100 の CPU 平均 ÷ 1.5 → **nginx 1367 m、compose 97 m** (OB の pdist-k3 と同じ式)。limits は今のまま (12800m)。
- HPA: ContainerResource (コンテナ別)、目標 70%、許容幅は既定 (0.1)、最小 1・最大 8。
- ほかの 11 サービスは 1 台固定・HPA 無し・枠は今のまま (rho-sn1 で U800C200 まで 1 台で取りこぼし 0、絞り 0% を確認済み)。
- 各点の始めに nginx・compose を 3 台 (基準の台数) に戻す。
- 1 点 = k6 慣らし 240 s + 計測 240 s。台数は計測窓の時間平均 (15 秒ごとに HPA の状態を記録)。
- k6 は rho.js (CLOSE_EVERY=20)、周波数固定 (no_turbo=1、cpufreq.sh status を保存)。

## 4. 配合 (3 つ) と事前の予測

予測は rho-sn1 (1 台) の CPU ÷ (0.7 × 枠) を切り上げた静的な試算。

| 配合 | 分離 nginx | 分離 compose | 同居 | 予測される損 | 引きずられる側 |
|---|---|---|---|---|---|
| U400C100 (対照) | 3 (x=2.14) | 3 (x=2.15) | 3 | 0 | なし |
| U200C200 (投稿寄り) | 2 (x=1.15) | 4 (x=3.99) | 4 | 約 2.7 コア (nginx 2 台分) | nginx |
| U800C100 (読み寄り) | 5 (x=4.32) | 3 (x=2.15) | 5 | 約 0.19 コア (compose 2 台分) | compose |

**nginx + home-timeline の予測 (同じ方法)**

| 配合 | 分離 nginx | 分離 home-timeline | 同居 | 予測される損 | 引きずられる側 |
|---|---|---|---|---|---|
| U400C100 (対照) | 3 (x=2.14) | 3 (x=2.12) | 3 | 0 | なし |
| U200C200 | 2 (x=1.15) | 4 (x=3.99) | 4 | 約 2.7 コア | nginx |
| U800C100 | 5 (x=4.32) | 3 (x=2.16) | 5 | 約 0.06 コア | home-timeline |

- 注意: home-timeline の枠 30 m は小さい。3 台で 1 Pod 約 15 m なので、1 m の揺れで利用率が約 5% 動く (HPA の許容幅 10% の半分)。台数が揺れやすい可能性がある。

- 見たいこと: 対照で損 0、投稿寄りで nginx が引きずられて大きな損、読み寄りで compose が引きずられて小さな損 (向きが入れ替わり、損の大きさは引きずられる側の枠で決まる)。
- U200C200 の compose は x=3.99 で 4 台と 5 台の境目。どちらでも nginx は引きずられる (損 2.7 か 4.1 コア)。

## 5. 回数と順番、時間

- 2 サイクル。各サイクル = 立て直し 1 回 (setup_rho.sh、投稿 15 万件、読みで 4 分温め) → 分離の 3 配合 → 同居の 3 配合 (サイクル 2 は同居が先)。配合の順はサイクルごとにシャッフル。
- 見積もり: 立て直し 約 21 分 × 2 + 12 点 × 約 9 分 + アームの切り替え → **約 2.7〜3 時間**。
- **2 組目の追加後**: 1 サイクル = 立て直し → 3 アーム × 3 配合 (アームの順はサイクルごとに変える: サイクル 1 = sep → coloc-compose → coloc-htl、サイクル 2 = coloc-htl → coloc-compose → sep)。18 点 × 約 9 分 + 立て直し 2 回 → **約 3.5〜4 時間**。投稿は 1 サイクルで約 57 万件増える。

## 6. 損の数え方

- 損 = 同居の時間平均台数 × (1367 + 97) − (分離 nginx の時間平均台数 × 1367 + 分離 compose の時間平均台数 × 97) [m] (loss-counting-time-average と同じ考え方)。
- 引きずりは計測窓の最頻の台数で判定し、揺れた点には印を付ける。

## 7. 限界 (先に書いておく)

- 1 組・2 サイクルだけ。統計的な検定はしない (傾向を見る試し)。
- 同居でも通信は ClusterIP 経由 (同居の得は見ない)。
- 投稿が 1 サイクルで約 38 万件増える (user-timeline などの CPU がわずかに増える)。
