# expmain/SN — Social Network の主要実験 (コピー)

原本はデスクトップの `~/ダウンロード/DeathStarBench/rendered/`、その控えがリポジトリの `../../socialnetwork/rendered/` (コミット 5c71bc9、pcap 以外)。ここは控えからのコピー (2026-12-23)。

| # | フォルダ | 日付 | 実験 | 元の場所 |
|---|---|---|---|---|
| 8 | `08-rho-sn1/` | 12-08〜09 | SN の ρ 本計測 (1・2 台固定 × 15 点 × 6 サイクル = 180 点、周波数固定、除外 0) | 実行結果 `../../socialnetwork/rendered/rho-sn1/`、道具 `../../socialnetwork/rendered/rho-sn/` |
| 9 | `09-coloc-sn2-main1/` | 12-18〜19 | SN の同居 HPA 実証 (分離 12 回 + 7 組 × 5 配合 × 3 回 = 135 点)。予測どおり 104/104、議論の余地あり 1、除外 0 | 実行結果 `../../socialnetwork/rendered/coloc-sn2/main1/`、道具 `../../socialnetwork/rendered/coloc-sn2/` |

## 分け方

- `data/` = 実行結果のフォルダをそのまま (ただし解析の出力と `LAUNCH.md` は抜いて下へ)。
- `analysis/` = 解析スクリプトと出力 (08: `analysis-rho-sn.*`・`rho-table.csv`、09: `main-*.csv`)。
- `plan/` = 起動記録 `LAUNCH.md`・計画・事前登録 (`PREREG.md` / `PREREG-main.md`)。
- `scripts/`・`manifests/` = 道具のフォルダにあった**いまの版** (SN は git で版を管理していなかったので、実験時の版かは確かめられない。事前登録・スクリプトの sha256 は `data/run.log` の先頭にある)。
- 09 では smoke 用の集計 (`smoke2_table.py`・`smoke3_table.py`) は入れていない。
- ここからは実行できない (スクリプトはデスクトップのパスを前提にしている)。
- 手引き = 各フォルダの `GUIDE.md` (`08-rho-sn1/GUIDE.md`・`09-coloc-sn2-main1/GUIDE.md`。ドライバとマニフェストが思ったとおりに動いたかを自分の目で確かめるための用語・処理の木・チェックリスト・照合結果)。
