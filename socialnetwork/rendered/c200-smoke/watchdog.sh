#!/bin/bash
# 見張り (cap-k6 から写した。2026-12-02、ユーザ指示「何かしらの問題がないかも、5分おきくらいに監視しておいてほしい」)。
# c200-smoke (2026-12-08): warm-smoke から写し、Job 名を k6rho に。warm-smoke: state-smoke3 から写した。DB のメモリ枠を 2 倍にしたので警告の基準も 2 倍 (home-timeline-redis 6144・mongodb 3072・他の redis 1536)。
# 5 分ごとに状態を watchdog.log へ 1 行。問題を見つけたら理由を出して exit 2 (= その時点で Claude に通知が来る)。
# 試験が終わったら (run.log に DONE、または setup.log に「止める」) exit 0。
cd "$(dirname "$0")"
# 立て直しの最中は古い Pod を見て誤報するので、setup が終わるまで待つ (2026-12-02 追加、2 回目の誤報を受けて)
until grep -qE "SETUP OK|止める" setup.log 2>/dev/null; do sleep 10; done
while true; do
  t=$(date -Is); prob=""
  grep -q "^DONE" run.log 2>/dev/null && { echo "$t 試験終了" >> watchdog.log; exit 0; }
  grep -q "止める" setup.log 2>/dev/null && prob="setup が件数不一致で停止"
  P=$(kubectl get pods -n sn-test --no-headers 2>/dev/null)
  rs=$(echo "$P" | grep -v k6rho | awk '$4!="0"{print $1"("$4")"}' | tr '\n' ' ')
  bad=$(echo "$P" | grep -v k6rho | grep -vE "1/1 +Running" | awk 'NF{print $1":"$3}' | tr '\n' ' ')
  oom=$(kubectl get pods -n sn-test -o jsonpath='{range .items[*]}{.metadata.name} {.status.containerStatuses[*].lastState.terminated.reason}{"\n"}{end}' 2>/dev/null | grep -i oom | tr '\n' ' ')
  k6f=$(kubectl get job k6rho -n sn-test -o jsonpath='{.status.failed}' 2>/dev/null)
  mem=$(free | awk '/Mem:/{printf "%.0f", 100*($2-$7)/$2}')
  tmp=$(cat /sys/class/thermal/thermal_zone*/temp 2>/dev/null | sort -n | tail -1); tmp=$((tmp/1000))
  nt=$(cat /sys/devices/system/cpu/intel_pstate/no_turbo)
  stage=$(tail -1 steps.csv 2>/dev/null | cut -d, -f1)
  # hpa-k6d: DB はメモリ枠の 8 割で警告 (home-timeline-redis は 2048Mi、他の mongodb・redis は 768Mi)
  db=$(kubectl top pod -n sn-test --no-headers 2>/dev/null | awk '/mongodb|redis/{gsub("Mi","",$3); lim=($1 ~ /^home-timeline-redis/)?6144:(($1 ~ /mongodb/)?3072:1536); if($3+0>0.8*lim) print $1":"$3"Mi"}' | tr '\n' ' ')
  echo "$t pods=$(echo "$P" | grep -c .) restarts=[$rs] notready=[$bad] mem=${mem}% temp=${tmp}C no_turbo=$nt last_step=[$stage] db_over600=[$db]" >> watchdog.log
  [ -n "$rs" ] && prob="$prob 再起動あり: $rs"
  [ -n "$oom" ] && prob="$prob OOMKilled: $oom"
  [ -n "$k6f" ] && [ "$k6f" != "0" ] && prob="$prob k6 Job 失敗"
  [ "$mem" -gt 85 ] && prob="$prob マシンのメモリ ${mem}%"
  [ "$tmp" -ge 95 ] && prob="$prob 温度 ${tmp}C"
  [ "$nt" != 1 ] && prob="$prob 周波数の固定が外れた"
  [ -n "$db" ] && prob="$prob DB メモリが枠の 8 割超え: $db"
  # notready は立ち上げ直後は正常なので、同じ Pod が 2 回続いたら問題とする (hpa-k6d: HPA で増えた Pod の立ち上げ中を誤報しないよう、名前で比べる)
  same=""; for b in $bad; do case " $prevbad " in *" $b "*) same="$same $b";; esac; done
  [ -n "$same" ] && prob="$prob Ready でない Pod が 5 分以上:$same"; prevbad="$bad"
  [ -n "$prob" ] && { echo "$t 問題:$prob" | tee -a watchdog.log; tail -2 watchdog.log | head -1; exit 2; }
  sleep 300
done
