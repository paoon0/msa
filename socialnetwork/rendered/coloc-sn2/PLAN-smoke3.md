# coloc-sn2 smoke3 の計画 (2026-12-17 作成、起動前)

ユーザ「おすすめの配合で行こう」(2026-12-17、スモークの範囲の案「全部 (分離 + pA〜pE を 1 サイクルずつ、約 7 時間)」をおすすめとして示した後)。
smoke2b/2c (旧 5 配合・pA〜pC) の後に決めた変更 (アーム pD・pE の追加、配合の入れ替え) を、本番と同じ設定で 1 サイクルずつ確かめる。

## 1. 目的
本番の設定で、6 アーム (sep・pA〜pE) × 新しい 5 配合 = 30 点が中止なしで最後まで回るか、取るべき記録が全部取れるかを確かめる。結果の数値で主張はしない。

## 2. 設計 (smoke2 からの変更は太字)
| 項目 | 値 | 出所 |
|---|---|---|
| 組 | nginx+user-timeline (Δρ 0.399) / post-storage+user-timeline (0.216) / compose+post-storage・compose+nginx・compose+user-timeline (経路違い = ∞) / **compose+text (Δg 0.0008)・compose+unique-id (Δg 0.0145)** | 12/15 ユーザ確定 + **12/17 ユーザ「compose + unique-idとcompose + textを加えよう」** |
| アーム | sep / pA (nginx+utl・compose+pstore) / pB (nginx+compose・utl+pstore) / pC (compose+utl) / **pD (compose+text) / pE (compose+unique-id)** | pA〜pC は私の仮置きのまま |
| **配合** | **U400C100 (基準) / U800C0 (読みだけ) / U0C200 (投稿だけ) / U200C200 (投稿寄り) / U800C50 (混合)**。5 つとも rho-sn1 の測定点 | **12/17 ユーザ「OBと同様に、片方が0になる配合も含めたい」→「その5配合でいこう」** |
| 枠 | 処理サービス 13 個 = rho-sn1 の U400C100・1 台の平均 ÷ 1.0 (基準 2 台)。`frames.csv` (変更なし) | 12/16 ユーザ、12/17「基準はU400C100でいい」 |
| HPA | 全 13 処理サービス、コンテナ別 70%、min 1 / max 12、様子見 30/30 s | 12/16 |
| 慣らし / 計測 | 300 s / 300 s、集計は内側 280 s | 12/16 |
| 開始台数 | 1 (点ごとに戻す) | OB と同じ |
| 順番 | 分離 1 サイクル → 同居 1 サイクル (pA → pB → pC → pD → pE)、配合はアームごとにシャッフル | 12/16 |
| 立て直し | 分離の始め + 同居のアームごと (REBUILD_EACH_ARM=1)。**投稿の最大 約 48 万件** (C の合計 550 × 600 s + 15 万) | 12/17 |
| 冷却待ち | 各点の前に 70℃ 以下 (最長 600 s) | 12/16、12/17「念のため入れておいて」(既定で入っている) |
| 疎通確認 | 点の始めに 1 秒おき最大 60 回 | smoke1 の対処 |

## 3. 取る記録
smoke2 と同じ。results.csv に **text・uniqid の台数と CPU の列を追加** (coloc_point.py の PAIR)。外した記録 (HPA yaml・namespace 別 CPU) はそのまま外す。

## 4. 見込み (rho-sn1 の 1 台の係数、HPA の許容幅と 1 台からの増え方を入れた試算)
| 配合 | 読み 3 つ (nginx/pstore/utl) | compose・text・unique-id | 損が出る組 |
|---|---|---|---|
| U400C100 | 2 | 2 | なし |
| U800C0 | 3 | 1 | compose+pstore/nginx/utl (compose が引かれる、各 +0.29 コア) |
| U0C200 | 1 | 3 | compose+nginx +4.1 / +pstore +1.1 / +utl +0.5 コア (読み側が引かれる) |
| U200C200 | 1 (utl 0.70 は境目 0.77 の手前) | 3 | U0C200 と同じ |
| U800C50 | 3 | 1 | U800C0 と同じ |
nginx+utl・pstore+utl・compose+text・compose+unique-id は全配合で損 0 の見込み。

## 5. スモークで確かめること
1. 30 点が中止なしで回る。
2. pD・pE で同居の形・枠・Endpoints の確認が通り、localhost の接続が 0 本でない (呼ばれる配合で)。片方が 0 の配合で、呼ばれない組に localhost_not_seen が付くのは想定どおり。
3. frames_ok・start_ok・k6 像がすべて 1、取りこぼし・失敗・Pending なし。
4. U0C200・U200C200 で投稿側が 3 台前後、ノードの予約の最大が 16 コアに収まる。
5. 投稿の最大・memcached のあふれ・メモリの最大・再起動。
6. 冷却待ちの秒数。

## 6. 時間の見込み
6 アーム × 約 69 分 (smoke2c の実測) ≈ 約 7 時間。

## 7. 手を加えたところ (報告用)
- 枠の丸め・media-frontend のマニフェスト値・nginx の Lua の書き換え (pA・pB のみ) は smoke2 と同じ。
- pD・pE は C++ の設定の写し (compose → text / unique-id を 127.0.0.1:9091) だけで、Lua は書き換えない。
- 台数・損の見込みは実測でなく rho-sn1 の係数からの試算。
