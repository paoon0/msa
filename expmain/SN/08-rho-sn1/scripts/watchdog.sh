#!/bin/bash
# 本番 (run_rho.sh) の見張り (2026-12-08、c200-smoke/watchdog.sh から写した)。
# 違い: 格子ごとに立て直すので、setup_rho.sh が動いている間 (と、その後の台数合わせ) は Pod の状態を見ない。出力フォルダは引数で渡す。
# 5 分ごとに状態を $OUT/watchdog.log へ 1 行。問題を見つけたら理由を出して exit 2 (= その時点で Claude に通知が来る)。実験は止めない。
# run.log に DONE が出たら exit 0。
# 使い方: bash /home/mizuki/ダウンロード/DeathStarBench/rendered/rho-sn/watchdog.sh /home/mizuki/ダウンロード/DeathStarBench/rendered/rho-sn1
OUT=${1:?出力フォルダ}
until [ -s "$OUT/run.log" ]; do sleep 10; done
prevbad=""
while true; do
  t=$(date -Is); prob=""
  grep -q "^DONE (中止)" "$OUT/run.log" 2>/dev/null && { echo "$t 問題: run_rho.sh が中止した ($(grep '^!!' "$OUT/run.log" | tail -1))" | tee -a "$OUT/watchdog.log"; exit 2; }
  grep -q "^DONE" "$OUT/run.log" 2>/dev/null && { echo "$t 試験終了 ($(grep '^DONE' "$OUT/run.log" | tail -1))" >> "$OUT/watchdog.log"; exit 0; }
  stage=$(tail -1 "$OUT/phases.csv" 2>/dev/null | cut -d, -f1-4)
  if pgrep -f "rho-sn/setup_rho.sh" >/dev/null || [ "$(tail -1 "$OUT/phases.csv" 2>/dev/null | cut -d, -f3)" = setup ]; then
    echo "$t 立て直し中 (Pod は見ない) last=[$stage]" >> "$OUT/watchdog.log"; prevbad=""; sleep 300; continue
  fi
  P=$(kubectl get pods -n sn-test --no-headers 2>/dev/null)
  rs=$(echo "$P" | grep -v k6rho | awk '$4!="0"{print $1"("$4")"}' | tr '\n' ' ')
  bad=$(echo "$P" | grep -v k6rho | grep -vE "1/1 +Running" | awk 'NF{print $1":"$3}' | tr '\n' ' ')
  oom=$(kubectl get pods -n sn-test -o jsonpath='{range .items[*]}{.metadata.name} {.status.containerStatuses[*].lastState.terminated.reason}{"\n"}{end}' 2>/dev/null | grep -i oom | tr '\n' ' ')
  k6f=$(kubectl get job k6rho -n sn-test -o jsonpath='{.status.failed}' 2>/dev/null)
  mem=$(free | awk '/Mem:/{printf "%.0f", 100*($2-$7)/$2}')
  tmp=$(cat /sys/class/thermal/thermal_zone*/temp 2>/dev/null | sort -n | tail -1); tmp=$((tmp/1000))
  nt=$(cat /sys/devices/system/cpu/intel_pstate/no_turbo)
  hpa=$(kubectl get hpa -n sn-test --no-headers 2>/dev/null | grep -c .)
  # DB はメモリ枠の 8 割で警告 (home-timeline-redis 6144Mi、mongodb 3072Mi、他の redis 1536Mi)
  db=$(kubectl top pod -n sn-test --no-headers 2>/dev/null | awk '/mongodb|redis/{gsub("Mi","",$3); lim=($1 ~ /^home-timeline-redis/)?6144:(($1 ~ /mongodb/)?3072:1536); if($3+0>0.8*lim) print $1":"$3"Mi"}' | tr '\n' ' ')
  nst=$(grep -c ',point,' "$OUT/phases.csv" 2>/dev/null); nbad=$(tr -d '\r' < "$OUT/results-times.csv" 2>/dev/null | awk -F, 'NR>1 && $NF!="ok"' 2>/dev/null | grep -c .)
  echo "$t pods=$(echo "$P" | grep -c .) restarts=[$rs] notready=[$bad] hpa=$hpa mem=${mem}% temp=${tmp}C no_turbo=$nt points=$nst status_not_ok=$nbad last=[$stage] db_over80=[$db]" >> "$OUT/watchdog.log"
  [ -n "$rs" ] && prob="$prob 再起動あり: $rs"
  [ -n "$oom" ] && prob="$prob OOMKilled: $oom"
  [ -n "$k6f" ] && [ "$k6f" != "0" ] && prob="$prob k6 Job 失敗"
  [ "$hpa" != 0 ] && prob="$prob HPA がある"
  [ "$mem" -gt 85 ] && prob="$prob マシンのメモリ ${mem}%"
  [ "$tmp" -ge 95 ] && prob="$prob 温度 ${tmp}C"
  [ "$nt" != 1 ] && prob="$prob 周波数の固定が外れた"
  [ -n "$db" ] && prob="$prob DB メモリが枠の 8 割超え: $db"
  [ "${nbad:-0}" -gt 0 ] && prob="$prob status が ok でない点が $nbad 個 (results-times.csv)"
  # Ready でない Pod は、同じ Pod が 2 回続いたら問題とする
  same=""; for b in $bad; do case " $prevbad " in *" $b "*) same="$same $b";; esac; done
  [ -n "$same" ] && prob="$prob Ready でない Pod が 5 分以上:$same"; prevbad="$bad"
  [ -n "$prob" ] && { echo "$t 問題:$prob" | tee -a "$OUT/watchdog.log"; exit 2; }
  sleep 300
done
