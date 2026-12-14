---
name: rho-three-decimals
description: ρ はスライド・表・報告で小数第三位まで書く (2 桁に丸めない)。丸めは 4 桁の元値から直接
metadata:
  node_type: memory
  type: feedback
  originSessionId: 2bdaa684-17b6-4786-bd2d-70706fabd1b2
  modified: 2026-11-24T00:47:11.825Z
---

ρ (閲覧 1 周 ÷ 購入 1 周の CPU 比) は、スライド・表・報告のどこでも **小数第三位まで** 書く。パワポのグラフのデータラベルも書式 `0.000` にする。丸めるときは `km2/experiments/rightsizing/analysis-rho5.txt` の 4 桁の値から直接丸め、3 桁の値を丸め直さない (二重丸めで ad 0.8552 → 0.855 → 0.85 になる)。

**Why:** 2026-11-24 ユーザ「小数第三位まで記述する方針で」。2 桁だと front 0.317 と reco 0.325 が両方 0.32 になり、ペアの ρ の差 (0.006〜0.013) が見えなくなる。発端はユーザが ad を 2 桁で 0.86 と確認したこと。

**How to apply:** ρ の差も 3 桁 (slide-table-pdistk3-3.md は既に 3 桁)。現行の値は mix-cpu5・1 台 (生カウンタ)。関連: [[rho-pair-selection-focus]] [[slide-table-ask-exclusions]]

**ρ の差 (2026-11-24 ユーザ指示):** スライドに書く ρ の差は、スライドに載せた 3 桁の ρ どうしの引き算にする (聞き手が見た数字で検算できるように)。4 桁から出した差 (slide-table-pdistk3-3.md) とは 5 組で 0.001 ずれる: front+reco 0.008 (表 0.007)、catalog+reco 0.014 (0.013)、checkout+cart 0.178 (0.179)、currency+checkout 0.259 (0.260)、checkout+front 0.309 (0.310)。並び順は同じ。
