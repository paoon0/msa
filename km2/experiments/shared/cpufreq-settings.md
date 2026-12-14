# CPU 周波数の設定と、固定・解除のコマンド (再現用)

2026-11-26 作成 (ユーザ指示「固定前と固定後の周波数もメモしておいて」「固定したときのコマンドと、固定を解除したときのコマンドもメモしておいて。再現性があるようにしたい」)。
スクリプトは同じフォルダの `cpufreq.sh`。各実験の起動時の状態は、実験ごとに `cpufreq-<名前>-start.txt` として保存している (例: `../rightsizing/cpufreq-mix-cpu5-start.txt` = 固定、`../rightsizing/cpufreq-mix-cpu6-start.txt` = 固定しない)。

## マシン

- CPU: 12th Gen Intel Core i7-1260P (Intel NUC12WSHi7)。P コア 4 個 × 2 スレッド = cpu0–7、E コア 8 個 = cpu8–15。
- 周波数の仕様 (OS の値): P コア 基本 2100 MHz・最大 4700 MHz、E コア 基本 1500 MHz・最大 3400 MHz、最小 400 MHz。
- ドライバ intel_pstate (active)。選べるガバナ = performance / powersave。SMT (HT) 有効。カーネル 7.0.0-38-generic (2026-11-26 時点)。

## 2 つの状態

| 項目 | 固定しない (OS の既定。2026-11-17 16:56 より前、2026-11-26 23:27 以降の mix-cpu6) | 固定 (2026-11-17 16:56 〜 2026-11-26 23:27) |
|---|---|---|
| ターボ (`intel_pstate/no_turbo`) | 有効 (0) | 無効 (1) |
| ガバナ (`scaling_governor`) | powersave | performance |
| EPP (`energy_performance_preference`) | balance_performance | performance |
| 下限 (`scaling_min_freq`) | 400 MHz | P 2100 / E 1500 MHz |
| 上限 (`scaling_max_freq`) | P 4700 / E 3400 MHz | P 2100 / E 1500 MHz |
| 実際の周波数 | 負荷と温度しだいで動く (例: pdistk3sep2 の窓の平均 約 3.2 GHz、2.9–3.4) | 負荷のあるコアは P 2100 / E 1500 に張り付く |

- 「固定しない」は OS の既定そのもの。**再起動すると必ずこの状態に戻る** (固定は永続化していない)。
- 固定中でも、温度による強制的な低下 (サーマルスロットリング) は防げない。確かめるのは熱低下カウンタの増分と P/E 別の窓内最大 (`km2/approach/related_work.md` §9.30)。`-times.csv` の `freq_ghz` は 16 スレッドの単純平均で休みのコア (約 400 MHz) が混ざるので、固定の証拠にならない。

## コマンド (リポジトリ直下で)

```sh
# 確認 (root 不要)。1 行目の no_turbo と、表の governor / epp / min / max の列を見る
bash km2/experiments/shared/cpufreq.sh status

# 固定 (2026-11-17 16:56:21 にこのまま実行)。MHz を省くと各コアの基本周波数 (P 2100 / E 1500)
sudo bash km2/experiments/shared/cpufreq.sh pin

# 解除 = 固定しない状態へ (2026-11-26 23:27:14 にこのまま実行)
sudo bash km2/experiments/shared/cpufreq.sh unpin
```

### スクリプトが書き込む値 (スクリプトが無くても同じ状態を作れるように)

`C=/sys/devices/system/cpu`、各コア `f=$C/cpuN/cpufreq`。

**pin** (この順):
1. `echo 1 > $C/intel_pstate/no_turbo`
2. 各コアで `echo performance > $f/scaling_governor`、`echo performance > $f/energy_performance_preference`
3. 各コアで、上限と下限の両方に `$f/base_frequency` の値を書く (下限が上限を超えると書き込みが拒否されるので、上げるときは上限 → 下限、下げるときは下限 → 上限の順)

**unpin** (この順。2026-11-26 に順番を修正):
1. `echo 0 > $C/intel_pstate/no_turbo` ← **必ず最初**
2. 各コアで `cpuinfo_min_freq` の値 → `scaling_min_freq`、`cpuinfo_max_freq` の値 → `scaling_max_freq`
3. 各コアで `echo powersave > $f/scaling_governor`、`echo balance_performance > $f/energy_performance_preference`

### 解除できたかの確かめ方

`status` で **no_turbo=0 かつ max の列が P 4700 / E 3400** なら成功。no_turbo=0 だけでは不十分。
- 理由 (2026-11-26 に実際に起きた): 旧 unpin はターボを有効にする前に上限を書いていた。ターボ無効の間は `cpuinfo_max_freq` が基本周波数 (2100 / 1500) を返すため、上限が基本周波数のまま残り、ターボを有効にしても周波数が上がらなかった。順番を直したあと打ち直して、正しい状態になったことを確認した。
- 2026-11-17 より前の測定は、OS の既定のまま (固定を一度もしていない状態) なので、このバグの影響はない。

## 切り替えの履歴

| 日時 | 操作 | 結果 |
|---|---|---|
| 2026-11-17 16:56:21 | `pin` | 固定 (ターボ無効、P 2100 / E 1500) |
| 2026-11-26 23:2x | 旧 `unpin` | 不完全 (上限が P 2100 / E 1500 のまま)。この状態では実験を回していない |
| 2026-11-26 23:27:14 | 修正後の `unpin` | 固定しない状態 (上限 P 4700 / E 3400)。直後に mix-cpu6 を起動 |
| 2026-12-01 16:10:19 | `pin` | 固定 (ターボ無効、P 2100 / E 1500、16 スレッドすべて min = max を確認)。SN の hpa-k6c (CLOSE_EVERY=20) のため。sudo のパスワードはユーザが渡した、どこにも書かない |

切り替えたら、この表に行を足す。
