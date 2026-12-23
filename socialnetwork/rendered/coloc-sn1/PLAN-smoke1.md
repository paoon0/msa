# coloc-sn1 試し運転 smoke1 の計画 (2026-12-14、実験前)

本番の計画は `PLAN-v2.md`。この試しは、本番の配管 (アームの切り替え、HPA、記録、CSV) が動くかを確かめるためのもので、結果の数値は傾向確認だけに使う。実験を走らせるのはユーザ。

## 本番 (PLAN-v2.md) との違い
- サイクル 1 回、配合 2 つ (**U400C100・U200C200**)、アームは 3 つとも (sep → coloc-compose → coloc-htl)。計 6 点。
- 投稿の事前投入 20000 件 (本番 15 万件)、読みの温め 60 s (本番 240 s)。
- 同じもの: 枠 (nginx 1367 / compose 97 / home-timeline 30 m)、HPA (ContainerResource 70%、増設窓・減少窓 30 s、1〜8 台)、各点 1 台から開始、慣らし 300 s・計測 240 s、CPU の式、周波数固定。
- 時間の見込み: 約 1 時間 15 分。

## 確かめること
1. run.log の「アーム確認」が 3 アームとも OK (compose が HTTP 200)。
2. arm-checks.csv で Service の宛先が想定どおり (同居なら nginx の Pod)。
3. hpa-timeline.csv に 3 つの Deployment の行、同居アームでは 2 本の指標が両方入る。
4. results.csv が 6 行、timeline_samples が約 14 個。
5. U200C200 で台数が動く (分離: nginx 2・compose 4・home-timeline 4 の見込み)。最後に台数が変わった時刻が計測窓の開始より前か。
6. events/ に台数変更の記録、memstats.csv に点の前後の行、run.log の先頭に sha256 の一覧。
7. cpu-raw.csv で、増えた直後の Pod の CPU が 0 m のまま張り付いていない。
