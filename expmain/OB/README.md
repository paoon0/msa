# expmain/OB — Online Boutique の主要実験 (コピー)

ルートの `../../EXPERIMENTS.md` で **☆** を付けた実験を、実験ごとのフォルダに**コピー**したもの (2026-12-23 作成、ユーザ指示)。
それまでここにあった 10 月の 4 実験 (◎ を付けたもの: fixed4-lb・mix-cpu2・pdist-k3 分離・同居) は `archive-202610/` へ移した (README もそこ)。

## 使う前に知っておくこと

- **原本は元の場所** (`km2/experiments/...`)。ここはコピー。数値を直すとき・論文の出所に書くときは元の場所を使う。
- **`scripts/` と `k6/` は実験したときの版**: 3 つとも、起動直前のコミット `331cb2f` (2026-11-22 00:18) から git で取り出した。mix-cpu5 (11/20 16:51 起動) は、そのコミット以前の未コミット状態で走ったので、`331cb2f` と完全に同じかは確かめていない (ログの START 行に設定値は残っている)。pdistk3sep3 のログには「commit=c52e224+未コミットの変更」とある。
- **`manifests/` はいまのファイルのコピー** (`km2/normal/`・`km2/variants/frontrecocatalogcart/` は 11/20 以降に変更なし)。ペアのマニフェストは `331cb2f` から取り出した。`km2/normal/CMD` (平文の認証情報) は入れていない。
- **`analysis/` と `plan/` はいまの版** (解析結果を出した版)。
- **ここからは実行できない**。スクリプトは実験マシンのパス (`/home/mizuki/ダウンロード/msa`) を前提にしている。
- SS・SN の ☆ は `../SS/`・`../SN/` に入れた (2026-12-23 にアプリ別に分けた)。

## 一覧

| # | フォルダ | 日付 | 実験 | 中身 |
|---|---|---|---|---|
| 5 | `05-mix-cpu5/` | 11-20〜21 | OB の ρ 測り直し (周波数固定・CLOSE_EVERY=20、1・2 台固定 × 17 点 × 6 サイクル) | data / scripts / k6 / manifests/normal / analysis (analysis-rho5 ほか) |
| 6 | `06-pdist-k3-sep3/` | 11-21〜22 | pdist-k3 分離の 3 回目 (基準。5 配合 × 12 サイクル) | data / scripts / k6 / manifests/normal / plan (枠 mc5) / analysis |
| 7 | `07-pdist-k3-pair3/` | 11-22〜23 | pdist-k3 同居の 3 回目 (10 組 + front3 × 5 配合 × 3 サイクル) | data / scripts / k6 / manifests (ペア・front3・normal) / plan / analysis |

手引き = 各フォルダの `GUIDE.md` (ドライバとマニフェストが思ったとおり動いたかを、ログと CSV で確かめる方法と、照合した結果。2026-12-23)。

6 と 7 は 1 つの実験の前半と後半なので、`plan/` と `analysis/` は同じものが両方に入っている。
番号は archive-202610 の 1〜4 の続き。詳細は `../../km2/experiments/summer2026/EXPERIMENTS.md` の同じ呼び名の行。
