# OB (namespace exp) で使ったイメージの指紋 (digest) の調査 (2026-12-15)

ユーザ「OBの方はどう？最後にイメージの指紋に変更はあるか調査できる？」。読むだけの調査 (Prometheus の kube_pod_container_info、Docker Hub / Artifact Registry の現在の指紋)。

## 調べ方
- Prometheus: `min/max by (image,image_id)(min/max_over_time(timestamp(kube_pod_container_info{namespace="exp",image_id!=""})[180d:1h]))`。**Prometheus の記録は 2026-11-02 22:59 から**しか無い (それ以前の OB 実験 = FOSE の 9 月分・10 月分はこの方法では確かめられない)。
- 配布元の今の指紋: 公式 = `https://us-central1-docker.pkg.dev/v2/google-samples/microservices-demo/<svc>/manifests/v0.10.3` の Docker-Content-Digest、自作 = Docker Hub API `mizuki0118/mygo` のタグ。
- マシン上の全イメージの控え: `~/ダウンロード/DeathStarBench/rendered/rho-sn1/images-node-20261215.csv`。

## 結果
| イメージ | 使った指紋 (先頭 12 桁) | Prometheus で見えた期間 | 配布元の今の指紋 | 判定 |
|---|---|---|---|---|
| 公式 9 つ (ad・cart・currency・email・payment・productcatalog・shipping・frontend・recommendation) `:v0.10.3` | ff1a059bb8f1 / 598efe871d02 / f7d6e530d10e / 59558f8e668e / d95567da89a5 / c358001d318f / b0125be448f9 / 83f44050fc5e / 2f3eae327b74 | 11/02〜12/01 で各 1 種類 | 全部同じ | 変わっていない |
| mizuki0118/mygo:checkout-lb | 48432f9cea35 | 11/02〜12/01 で 1 種類 | 同じ (Hub の最終更新 2026-10-06) | 10/06 以降変わっていない |
| mizuki0118/mygo:frontend-lb | 62cdb5c1ac54 | 同上 | 同じ (2026-10-06) | 同上 |
| mizuki0118/mygo:reco-lb | 6234e86f9e5a | 同上 | 同じ (2026-10-06) | 同上 |
| mizuki0118/mygo:bunpupaymail | b9a7d8b0a6f1 | 11/03 のみ | 同じ (2026-06-28) | 変わっていない |
| redis:alpine (cart の保存先) | 09160599abd2 | 11/02〜12/01 で 1 種類 | **違う** (7c001f908c1f、Hub 更新 2026-12-11) | マシン上は古いまま。別のマシン・取り直しでは別物になる |
| grafana/k6 | 3e4186aea62e (11/02〜11/10)、3d8e5c7f1d53 (11/17〜) | **2 種類** | — | **変わった**。`:latest` だったため。11/22 (コミット 331cb2f) に 3d8e5c7f… へ固定。マシン上には k6 の版が 5 つ残っている = 11/02 より前にも版が替わっていた可能性が高い |

## 意味
- サービス本体 (公式 v0.10.3 と自作 -lb) は、確かめられる範囲 (11/02 以降) で一度も変わっておらず、配布元の今の指紋とも一致。自作 -lb は 10/06 に作ってから Hub で更新されていない。
- **負荷をかける k6 は、11/22 に固定するまで版が替わっていた。** それより前の OB 実験は、実験ごとに k6 の版が違った可能性がある (どの実験がどの版かは 11/02 より前は不明)。
- redis:alpine は版を固定していない。いまのマシンでは古いものが使われ続けているが、再現するときは指紋 09160599abd2… を指定する必要がある。

## 実験ごとの指紋の控え (2026-12-15、ユーザ「11/2以降に行われた実験のイメージが同じものは、指紋をとっておいて」)
- スクリプト: `experiment_image_digests.py` (同じフォルダ、読むだけ) → `image-digests-by-experiment.csv` (BOM、657 行 = 実験 × イメージ。sha256 2d1b2a9c6e8a8dcf29186e04dabd8f85723f049c1ca656c9c55015d8809a782a)。
- 対象: 11/02 以降の 50 実験 (本番・試し)。時間帯は *times*.csv の k6 の開始の最小〜最大、times 表の無い SN のフォルダは run.log の ISO 時刻。前後 10 分の余白。
- **結果: 50 実験すべてで、どのイメージも実験中は指紋 1 種類 (「混在」0 件)。** k6 だけ時期で分かれる: 11/02〜11/10 の 11 実験 (OB mix-cpu3・pdist-k3 2 回目・SS mix-cpu3b など) は 3e4186aea62e…、11/17 以降の 39 実験 (OB mix-cpu4/5/6・pdist-k3 3 回目、SN すべて) は 3d8e5c7f1d53…。ほかのイメージは上の表と同じ指紋。
- 拾えなかったもの: SN の hpa-test・hpa-k6b・hpa-k6c・hpa-wrk2 (11/14〜11/16、時刻の表も run.log も無い)。ただし sn-test は 11/14 以降どのイメージも指紋 1 種類なので、同じ指紋で動いていたと言える。smoke-times-20261102 は開始が Prometheus の記録の始まり (11/02 22:59) と重なる。
