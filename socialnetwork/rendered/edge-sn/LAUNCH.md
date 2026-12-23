# edge-sn: SN のサービスペアごとの通信量 (affinity) の実測

- ユーザ指示 (2026-12-10):「snのアフィニティは求められる？」→ 説明 →「試してみて」。
- スクリプト: `edge-traffic-sn.sh` (Sock Shop の `msa/sockshop/experiments/edge-traffic-ss.sh` を写して SN 用に)、数え方 `edge_pairs_sn.py` (同 `edge_pairs_ss.py` から。変更 = Pod 名から deploy 名を取る正規表現、k6 の名前 k6rho、表示幅)。
- 設計: ρ 本計測の 1 台の格子と同じ立て方 (setup_rho.sh で立て直し → 13 サービス 1 台・HPA 無し → 投稿 15 万件 → U400 で 240 s 温め) → 全 Pod に観測用エフェメラルコンテナ (nicolaka/netshoot) → 基準点 U400C100 を 3 回、各 k6 = 60 s 捨て + 180 s、録る区間 = k6 開始 +71 s から 160 s。各 Pod の eth0 を tcpdump (snaplen 96)、1 パケットは送り手の Pod でだけ数える (IP 全長 = IP+TCP ヘッダ込み、Ethernet 14 B は含まない)。
- 基準点 U400C100 は Claude が選んだ (ρ の格子の中ほど)。
- 起動 2026-12-10T14:01:48+09:00 (run.log の START も 14:01:48)。結果: **中止** (14:31:16、スクリプト自身が停止)。立て直し・投入 150,401 件・温めまでは正常。観測用コンテナが 10 分待っても起動 0/27 → 止めた。原因 = nicolaka/netshoot のイメージ (約 130 MB) がこのマシンに無く、Docker Hub からの取得が約 90 KB/s と遅かった (14:14:20 開始、14:32 時点で 98.6/129 MB。レート制限ではない: 残り 99/100)。対応: 待ちを 40 分に延ばした (edge-traffic-sn.sh)。取得が終わればイメージは手元に残るので、やり直しでは待たない見込み。やり直しはユーザの指示待ち。
- 打ったコマンド (原文):
  `E=/home/mizuki/ダウンロード/DeathStarBench/rendered/edge-sn; nohup bash -c "OUT=$E bash $E/edge-traffic-sn.sh" > $E/nohup.log 2>&1 &`
- 測定後の sn-test にはエフェメラルコンテナが残る (消せない)。次に測るときは立て直す (run_rho.sh・本スクリプトは最初に立て直すので問題ない)。
- 2026-12-10 14:36:52 イメージの取得が終わり、残っていた観測用コンテナ 28 個 (1 回目の 27 + 診断で足した 1) がすべて起動した。イメージは手元に残った。

## やり直し (2 回目)
- ユーザ「やり直して」。1 回目の出力は `try1/` に移した (run.log・k6/・setup/・空の CSV)。
- 起動 2026-12-10T14:41:57+09:00。結果: 実行 (DONE 15:09:32、3/3 回)。待ちを 40 分に延ばした版。
- 打ったコマンド (原文): `E=/home/mizuki/ダウンロード/DeathStarBench/rendered/edge-sn; mkdir -p $E/try1; mv $E/run.log $E/nohup.log $E/k6 $E/setup $E/pcap $E/results-edge-sn.csv $E/results-edge-sn-times.csv $E/try1/ 2>/dev/null; nohup bash -c "OUT=$E bash $E/edge-traffic-sn.sh" > $E/nohup.log 2>&1 &`

## 結果 (2 回目、U400C100 × 3 回、各 160 s、1 台)
- k6: 読み 400.0・投稿 100.0 回/s、取りこぼし・失敗 0、録った区間の余白 始め 10.0〜11.0 s / 終わり 8.0〜8.4 s、再起動なし。
- サービス間の合計 (k6 を除く) 3,007 / 3,028 / 3,046 MB。組ごとの IP バイト量 (3 回平均、sd はかっこ内):
  - post-storage-memcached ↔ post-storage-service 1,115 MB (0.8)、k6 ↔ nginx-thrift 945
  - **スケール対象どうし**: nginx-thrift ↔ user-timeline 719 (0.5)、post-storage ↔ user-timeline 715 (0.5)、compose-post ↔ text 28.0、compose-post ↔ post-storage 21.5、compose-post ↔ nginx 17.1、text ↔ url-shorten 14.8、home-timeline ↔ social-graph 9.3、text ↔ user-mention 7.2、compose-post ↔ media 6.2 / user 5.5 / home-timeline 5.4 / user-timeline 4.8
  - DB: user-timeline-mongodb ↔ user-timeline 153 (sd 18 = 回ごとに大きく揺れる)、home-timeline-redis 62、post-storage-mongodb 52、user-timeline-redis 29
- ρ との対比 (1 台): 通信の太い上位 2 組はどちらも ρ が離れている (nginx 0.17 ↔ user-timeline 0.57、post-storage 0.35 ↔ user-timeline 0.57)。投稿だけの組 (compose ↔ text など、g≈0 で近い) は 30 倍以上細い。
- 集計はその場の python (未保存)。生データ results-edge-sn.csv (1 行 = 回 × 送り手 × 宛先 × プロトコル、BOM)。
