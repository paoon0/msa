#!/usr/bin/env bash
# Sock Shop: 周波数固定 (ターボ無し) での耐久スモーク — 混合を主にして、ρ の格子の配合と上限を決める材料を取る (2026-12-20)。
#   計画書: PLAN-ss-stress2.md。旧版 measure-stress.sh (10/20、非固定、混合 1 本) はそのまま残す (results-stress.csv の出所)。
#
# 旧版との違い:
#   * 混合のラダーを複数本流す (MIX_LADDERS を「|」で区切る。各ラダーは 閲覧÷購入 の比が一定の点を弱い順に並べたもの)
#   * 打ち切りは取りこぼし 1% 超のまま (安全装置)。front-end の頭打ちは事後に判定する (10/20 の試験では取りこぼしが
#     出ないまま front-end が約 1 コアに張り付いたため、取りこぼしでは頭打ちを検出できない)
#   * 起動前に周波数がターボ無しで固定されているかを確かめ、固定されていなければ止める
# 設定は ρ の測定と同じ: 1 台固定・HPA 無し・冷却待ち 70℃ (最長 600 s)・各点の後 60 s 休み・慣らし 300 s (利用者の登録もここで 1 回)。
#   1 点 = ウォームアップ 60 s + 計測 120 s。ラダーごとに立て直す。
#
#   nohup bash /home/mizuki/ダウンロード/msa/sockshop/experiments/measure-stress2.sh > .../stdout-stress2.txt 2>&1 &
set -u
DIR=/home/mizuki/ダウンロード/msa/sockshop/experiments
NC=${CYCLES:-1}
CYCLE_FROM=${CYCLE_FROM:-1}
BUY_STEPS=${BUY_STEPS:-"b20 b30 b40 b50 b60 b70 b80"}
VIEW_STEPS=${VIEW_STEPS:-"v80 v120 v160 v200 v240 v300 v360"}
MIX_LADDERS=${MIX_LADDERS:-"b15v15 b20v20 b25v25 b30v30 b35v35 b40v40 b45v45 b50v50 b60v60|b10v25 b14v35 b18v45 b22v55 b26v65 b30v75 b34v85 b38v95 b44v110|b8v40 b10v50 b13v65 b16v80 b19v95 b22v110 b25v125 b28v140 b32v160"}
CSV=${CSV:-$DIR/results-stress2.csv}
export REPLICAS=1 CYCLES=1 ORDER=asc STOP_DROP_PCT=${STOP_DROP_PCT:-1} WARM=${WARM:-60} MEAS=${MEAS:-120} \
       COOL_TEMP=${COOL_TEMP:-70} COOL_MAX_WAIT=${COOL_MAX_WAIT:-600} REST_POINT=${REST_POINT:-60} \
       PREWARM=${PREWARM:-300} PREWARM_POINT=${PREWARM_POINT:-b20v100} CSV

# 周波数の確認 (ターボ無し・最大 = 最小 = 基準)。固定でなければ止める
nt=$(cat /sys/devices/system/cpu/intel_pstate/no_turbo 2>/dev/null)
loose=$(for c in /sys/devices/system/cpu/cpu[0-9]*/cpufreq; do
  [ "$(cat $c/scaling_max_freq)" = "$(cat $c/scaling_min_freq)" ] || echo x; done | wc -l)
if [ "$nt" != 1 ] || [ "$loose" != 0 ]; then
  echo "!! 周波数が固定されていない (no_turbo=$nt、最大≠最小のコア $loose 個)。止める" | tee -a "${CSV%.csv}.log"; exit 1; fi

IFS='|' read -r -a MIX <<< "$MIX_LADDERS"
echo "==== SS-STRESS2 START $(date -Is) cycles=$NC from=$CYCLE_FROM buy=[$BUY_STEPS] view=[$VIEW_STEPS] mix=${#MIX[@]}本 [$MIX_LADDERS] stop>${STOP_DROP_PCT}% no_turbo=$nt csv=$CSV ====" | tee -a "${CSV%.csv}.log"
for c in $(seq $CYCLE_FROM $(( CYCLE_FROM + NC - 1 ))); do
  # ラダーの順はサイクルごとに入れ替える (奇数 = 混合 → 購入 → 閲覧、偶数 = 逆順)
  L=(); for i in "${!MIX[@]}"; do L+=("mix$((i+1))"); done; L+=(buy view)
  if [ $(( c % 2 )) = 0 ]; then L=($(printf '%s\n' "${L[@]}" | tac)); fi
  for l in "${L[@]}"; do
    case $l in buy) pts=$BUY_STEPS;; view) pts=$VIEW_STEPS;; mix*) pts=${MIX[$(( ${l#mix} - 1 ))]};; esac
    echo "---- cycle $c ladder $l [$pts] $(date -Is)" | tee -a "${CSV%.csv}.log"
    CYCLE_START=$c POINTS="$pts" bash $DIR/measure-mix-cpu.sh
  done
done
echo "==== SS-STRESS2 DONE $(date -Is) ====" | tee -a "${CSV%.csv}.log"
