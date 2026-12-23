# SN (DeathStarBench socialNetwork) の実験結果の控え

- 2026-12-23 に `~/ダウンロード/DeathStarBench/rendered/` からコピーした (ユーザ指示「pcap 以外を研究リポジトリへ」)。**元の場所はそのまま残っており、実験スクリプトや記録 (LAUNCH.md・related_work.md・メモリ) のパスは元の場所を指す。**
- 除いたもの:
  - `edge-sn/pcap/**/*.pcap` (パケットの丸ごとの記録、計 1.7 GB)。元の場所にだけある。
  - `__pycache__/` (Python が自動で作るもの)。
  - `dsb-fork-0d49cb4d37/.git` (入れ子の git リポジトリ)。中身のファイルは残した。出所は https://github.com/dimoibiehg/DeathStarBench.git のコミット 0d49cb4。
- 鍵 (`dsb-fork-*/socialNetwork/keys/`)・JWT の既定値 "secret"・テスト利用者のパスワードは DeathStarBench が公開している既定値で、配布元と同じもの (鍵は配布元とハッシュ一致を確認)。
- コピーしたのは 12/23 時点の内容。この後に SN の実験を足したら、もう一度コピーし直す必要がある。
