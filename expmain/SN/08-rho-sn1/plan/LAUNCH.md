# rho-sn1: SN の ρ 本計測 (6 サイクル)

- ユーザ指示 (2026-12-08):「了解。では本計測を始めてほしい」(rho-sn-smoke2 の結果報告と、ρ の表し方の選択肢 1〜3 を示した後)。
  選択肢は指定がなかったので、事前登録 (rho-sn/PREREG.md) は変えずに開始 (= 選択肢 1、ρ のまま)。
- 起動 2026-12-08T23:10:52+09:00 (run.log の START も 23:10:52)。結果: 実行 (完了)。
- 打ったコマンド (原文):
  `mkdir -p $D/rho-sn1; cd $D; nohup bash -c "OUT=$D/rho-sn1 bash $D/rho-sn/run_rho.sh" > $D/rho-sn1/nohup.log 2>&1 &`
  (D=/home/mizuki/ダウンロード/DeathStarBench/rendered)
- 既定値: CYCLES=6 (1〜6)、REPLICAS="1 2" (奇数サイクルは 1 台→2 台、偶数は逆)、15 点、WARM 60 s、MEAS 180 s、事前投稿 15 万件、慣らし U400 240 s、SEED 20261208、マニフェスト sn-test-state3-nosave.yaml、HPA 無し。
- 起動前の確認: no_turbo=1、promq (sn-tools) Running、sn-test に Job 無し、ディスク空き 807G。
- 見張り: rho-sn/watchdog.sh rho-sn1 (5 分ごと、watchdog.log)。

## 結果 (DONE 2026-12-09T15:29:52+09:00、所要 16 時間 19 分)
- 180 点 (6 サイクル × 1 台/2 台 × 15 点) すべて point_status = ok、row_status 5040 行すべて ok。
- 取りこぼし (窓)・失敗率 全点 0、絞り 0% (全行)、再起動 0 回、台数照合 324 行すべて ok・HPA 0。
- 周波数 (ノード平均) 1.23〜1.80 GHz、最高温度 47〜59℃、no_turbo=1 を維持。見張りの問題通知なし。
- 除外規則 (PREREG.md) に当たる点・行は 0。解析は未着手 (ユーザの指示待ち)。

## アヌビスの解析前点検 (2026-12-09、ユーザ「想定と違うことが起こっていないか、アヌビスに精査してもらってほしい」)
- 計測は再現できた: usage_mc を raw から再計算して最大差 0.05 m、窓の余白 10/10 s、k6 の achieved 誤差 ≤0.017/s、投稿数 = C×240 が全点で一致、持ち越しなし。
- 問題 1: 10 サービス (compose・home-timeline・social-graph・text・unique-id・url-shorten・user-mention・user・media・media-frontend) は U だけの点で CPU が全行 0.00 m (Claude も再確認) = 読みの経路外で真の β=0。
  当てはめの β は U×C の交互作用が漏れて ±に小さくずれ、ρ=ν/β が −1118〜+569 の無意味な値を狭い区間で出す (例 user-mention −120 [−126,−115])。PREREG どおりの比較は「投稿だけのサービスどうしが遠い」と逆の結論になる。media-frontend は β=ν=0 で 0 除算。
- 問題 2: OB の analyze_rho2.py は BOM・列名・0 除算でそのままは動かない。SN 版は差分を記録する。
- 注意: ρ の順序 nginx 0.170 < post-storage 0.353 < user-timeline 0.569 (1 台) はどの当てはめでも不変だが、絶対値は交互作用・範囲で ±30%。U×C 交互作用は全サービスで正 (ノード負荷の効果と推測)。
  user-timeline 残差は順番・投稿数と正相関 (格子内 +3%、ρ はほぼ不変、PREREG の報告項目)。DB は格子内で定常でない。ρ は 1 台/2 台で区間が重ならない (nginx 0.170 vs 0.182)。2 台の Pod 偏りは nginx 以外で 0.55〜0.59 (最大 0.79)。
- 検算スクリプト: セッション一時のスクラッチパッド (未保存) → TODO。

## 解析 (2026-12-09、ユーザ「解析していいよ」→ 点検後「1 いいけど / 2 やって / 3 了解」)
- コマンド: `cd rho-sn1 && python3 -I ../rho-sn/analyze_rho_sn.py > analysis-rho-sn.txt` → `analysis-rho-sn.txt`、`analysis-rho-sn.csv` (BOM)。除外 0 件。
- ρ (1 台 / 2 台、ブートストラップ 95%): nginx 0.170 [0.164,0.175] / 0.182 [0.178,0.187]、post-storage 0.353 [0.344,0.363] / 0.357 [0.340,0.375]、user-timeline 0.569 [0.565,0.574] / 0.593 [0.581,0.606]。3 組とも区別できる。
- 残り 9 サービスは「経路外」、media-frontend は「呼ばれない」。g=β/ν は 9 サービスで |g| ≤ 0.017、読みの 3 サービスは 1.7〜5.9 (100 倍以上離れる)。
  ただし経路外どうしの g の差も 36 組中 35 (1 台) / 29 (2 台) で「区別できる」と出る (区間が非常に狭いため。差は ≤0.025 で、交互作用の漏れ)。統計的に区別できても実質的な差ではない、と報告する。
- 交互作用 γ は 3 サービスとも正で 0 を含まない。交互作用を入れた ρ は nginx 0.142、post-storage 0.256、user-timeline 0.533 (1 台)。
- PREREG 追加確認: user-timeline 残差と投稿数 = 1 台 +0.21 m/1 万件 (r=+0.39)、2 台 +0.07 m/1 万件 (r=+0.15)。

## ρ の出所の検算 (2026-12-15、ユーザ「考えられるデータで計算を行って値を出し直して。一致すれば手順を記録して」)
生データから表までの全段を計算し直し、**すべて一致**した。手順 (どれも読むだけで、実験には触れない):
1. **Prometheus → results-raw.csv**: `python3 -I rho-sn/verify_rho_chain.py --prom` の段 2。点ごとに 1 Pod (180 点) を Prometheus (保存 180 日 = 2027-06 ごろまで) に問い合わせ直し、記録の時刻と CPU 累計が **180/180 一致**。問い合わせの式は write_point.py:89、時刻の範囲は results-times.csv の prom_from・prom_to。
2. **results-raw.csv → results.csv の usage_mc**: 同じスクリプトの段 1。Pod ごとに (窓内の最後 − 最初) ÷ 時刻差 × 1000 を足す。**5040 行すべて最大差 0.05 m** (丸めのみ)。
3. **results.csv → analysis-rho-sn.csv (ρ・β・ν・g と区間)**: results.csv をスクラッチにコピーして `python3 -I rho-sn/analyze_rho_sn.py <コピー>` → 出力 CSV が **バイト単位で一致** (txt は出力先パスの 1 行だけ違う)。
4. **analysis-rho-sn.csv → rho-table.csv**: 12/10 に作り方を残さず作っていた表。`python3 -I rho-sn/make_rho_table.py analysis-rho-sn.csv <出力>` (2026-12-15 新規、H/U/C の○×はコードで確かめた呼び出し経路の定数) → **バイト単位で一致**。
- 残る穴: rho-sn1 実行時のスクリプトの sha256 は記録していない (今のファイルが当時と同じことは出力の一致からの推定)。イメージは `:latest` (Prometheus の記録にコンテナ ID は残る)。`rendered/` はどの git にも入っていない。

## 再現性の審査 (アヌビス 2026-12-15)
計算の鎖は再実行で一致 (掲載可)。手を加えた部分・説明の訂正・再現性の不足は `km2/approach/related_work.md` §9.33「ρ の手順説明の再現性審査」に全部まとめた。要点: ρ はモデルの形で −35〜+19% 動く (区間はサイクル間だけ)、nginx の切片は負 (外挿)、PREREG は計測後に追記・git 無し、イメージ :latest、rendered/ が git 管理外、実行時 sha256 無し。
- イメージの digest (2026-12-15、Prometheus の kube_pod_container_info を rho-sn1 の最初の点 1796739923 と 1796800000 で引いた。いま sn-test で動いているものとも同じ): social-network-microservices@sha256:a845266e98ce15d204ee7b98d41a2a95820af525013ce70f14104f5b9b5e92b6 (11 コンテナ)、openresty-thrift@sha256:6c295fda3c2f6b941d85ebf16421bafac0dcf72450c96f53a2d031b29d8c81ef、media-frontend@sha256:272049995f2929435b91da34f20fc16216a7f974d1b8f9afa0ccbb529f1a9840、jaeger all-in-one@sha256:ab6f1a1f0fb49ea08bcd19f6b84f6081d0d44b364b6de148e1798eb5816bacac、redis 6.2.4@sha256:6bc98f513258e0c17bd150a7a26f38a8ce3e7d584f0c451cf31df70d461a200a、mongo 4.4.6@sha256:6efa052039903e731e4a5550c68a13c4869ddc93742c716332883fd9c77eb79b、memcached 1.6.7@sha256:007b9ca55759c6ef3dcc9a08be6b45b31147bdd1db28358280fd62360387b9dd、k6@sha256:3d8e5c7f1d53ec59408c2ffbd9943602a0985ffcbd4a2430ec00f3ffca89796e。
- ユーザ決定 (2026-12-15): 審査の「PREREG の計測前の証拠」と「環境表」は対応不要 (「4 必要ない 5 必要ない」)。
- イメージが更新された可能性の調査 (2026-12-15、ユーザ「ρの測定実験時のイメージが今に至るまで更新された可能性があるか調査できるか」): (1) Prometheus の過去 180 日 (sn-test の記録が始まった 2026-11-14 15:59 以降) で、social-network-microservices の digest は a845266e… の 1 種類だけ、openresty-thrift も 6c295fda… の 1 種類だけ (image_id 空の行 81 件は起動前の Pod)。(2) Docker Hub の deathstarbench/social-network-microservices:latest は最終更新 2024-06-27 で digest a845266e… (= 使ったものと同じ)。openresty-thrift:xenial の最終更新は 2021-04-26。→ rho-sn1 から今まで、使っているイメージは変わっていない。
- マシン上のイメージの指紋の控え (2026-12-15 20:21、ユーザ「現在マシンにあるイメージの指紋をとっておける？」): `rho-sn1/images-node-20261215.csv` (BOM、50 件、列 = ノード・digest・名前・サイズ・いま使っている namespace・取得時刻。`kubectl get nodes -o json` の status.images と `kubectl get pods -A` の imageID から作成。読むだけ)。sha256 7a99a47d455177726f99854c272aa7661369c402978a20135bc3f8f18d45162d。SN で使う 7 つ (social-network-microservices a845266e…・openresty-thrift 6c295fda…・media-frontend 27204999…・mongo 4.4.6・redis 6.2.4・memcached 1.6.7・jaeger) は上の rho-sn1 当時の digest と一致。

## 点の開始時の温度 (2026-12-17 追加調査、ユーザ「開始で70度を超えていた点はあった？」)
- rho-sn1 には冷却待ちが無いため、各点の k6 開始直前 30 s の最高温度を Prometheus (node_hwmon_temp_celsius) から読み直した。`python3 -I start_temp.py results-times.csv` → `start-temp.csv` (180 点)。
- CPU コア温度 (coretemp) 40〜53℃、全センサの最大 44.9〜56.0℃。70℃ を超えた点は 0 (coloc-sn2 の冷却待ちの基準 70℃ には一度もかからない条件だった)。
