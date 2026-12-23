#!/bin/bash
# coloc-sn1 の駆動 (2026-12-14 作成、rho-sn/run_rho.sh の作法に合わせた SN 版)。計画は PLAN.md。実験を走らせるのはユーザ (この作成時には走らせていない)。
# 何を測るか: SN の nginx-thrift (N)・compose-post-service (C)・home-timeline-service (H) を 3 つのアームで HPA (コンテナ別 CPU 70%、min 1 / max 8) にかけ、
#   U (読み) と C (投稿) の配合を 3 つ流して、窓の中の時間平均の台数・CPU を録る。損 = 同居台数 × 枠の和 − 分離台数 × 枠 (analyze_coloc.py)。
#   アーム: sep (3 つとも別々、HPA 3 つ) / coloc-compose (N+C 同居の HPA 1 つ (2 本) + H 単独) / coloc-htl (N+H 同居の HPA 1 つ (2 本) + C 単独)。
#   枠 requests.cpu = N 1367m / C 97m / H 30m (limits は元のまま)。ほかの 10 サービスは 1 台固定・HPA 無し。
# 1 サイクル = 立て直し (setup_rho.sh、rho-sn の写し) → 全部 1 台・HPA 無しを確認 → 周波数確認 → 投稿を PREFILL 件まで投入 → 読み PREWARM_U を PREWARM 秒 (温め)
#   → アーム A の 3 配合 (シャッフル) → アーム切り替え → アーム B → アーム C。アームの順: 奇数サイクル = sep → coloc-compose → coloc-htl、偶数 = 逆順。
# 各点: HPA を全部消す → 対象 Deployment を START_REPLICAS 台に戻して Ready・Endpoints を確認 → HPA を apply → k6 (rho.js と同じ Job) → 窓 [WARM+10, WARM+MEAS-10] → HPA を消す・k6 Job を消す。
# 記録: phases.csv / replicas-check.csv / restarts.csv / arm-checks.csv (切り替えと各点の状態確認) / hpa-timeline.csv (15 秒ごと、バックグラウンドの記録係) /
#   results.csv (1 行 = 1 点。台数・CPU・k6) / cpu-all.csv / cpu-raw.csv / results-times.csv / cpufreq/ / k6/ (ログは上書きしない名前) / setup/ / run.log。すべて BOM 付き CSV。
# 止める条件 (DONE (中止) を書いて exit 1): 立て直しの失敗、全部 1 台・HPA 無しが確認できない、アーム切り替えの失敗 (Ready・Endpoints・compose の疎通)、
#   点の始めの台数戻しが 300 s で揃わない、周波数の固定が外れた (no_turbo != 1)、投稿が PREFILL の 95% に届かない。
#   点ごとの保存: events/ (HPA の台数変更 SuccessfulRescale と FailedScheduling のイベント JSON)、memstats.csv (点の前後の post-storage-memcached の stats)。
#   止めずに印を付けるもの: 窓の中の Pending (point_status = pending_in_window)、再起動 (restarted:...)、k6 の取りこぼし・失敗 1% 超、k6 が終わらない・要約が無い。
# 使い方: OUT=/home/mizuki/ダウンロード/DeathStarBench/rendered/coloc-sn1/run1 bash /home/mizuki/ダウンロード/DeathStarBench/rendered/coloc-sn1/run_coloc.sh
#   環境変数: OUT (必須) CYCLES=2 CYCLE_START=1 WARM=300 MEAS=240 (PLAN-v2.md: 開始 1 台・慣らし 300 s。第 1 版は 3 台・240 s) MIXES="U400C100 U200C200 U800C100" START_REPLICAS=1 SEED=20261214 PREFILL=150000 PREWARM=240
#            FILL_RATE=400 PREWARM_U=400 ARMS_ODD="sep coloc-compose coloc-htl" (偶数サイクルは逆順)
#   試し: CYCLES=1 MIXES="U400C100 U200C200" PREFILL=20000 PREWARM=60 OUT=... (WARM・MEAS は本番と同じ。LAUNCH.md)
set -u
D=$(cd "$(dirname "$0")" && pwd)
OUT=${OUT:?OUT (出力フォルダ) を指定する}
CYCLES=${CYCLES:-2}
CYCLE_START=${CYCLE_START:-1}
WARM=${WARM:-300}
MEAS=${MEAS:-240}
MIXES=${MIXES:-"U400C100 U200C200 U800C100"}
START_REPLICAS=${START_REPLICAS:-1}
SEED=${SEED:-20261214}
PREFILL=${PREFILL:-150000}
FILL_RATE=${FILL_RATE:-400}
PREWARM=${PREWARM:-240}
PREWARM_U=${PREWARM_U:-400}
ARMS_ODD=${ARMS_ODD:-"sep coloc-compose coloc-htl"}
MANIFEST=${MANIFEST:-/home/mizuki/ダウンロード/DeathStarBench/rendered/rho-sn/sn-test-state3-nosave.yaml}
NS=sn-test
RHO=/home/mizuki/ダウンロード/DeathStarBench/rendered/rho-sn
CPUFREQ=/home/mizuki/ダウンロード/msa/km2/experiments/shared/cpufreq.sh
REC_INTERVAL=15
# 1 台固定の 10 サービス (HPA 無し)。N・C・H は HPA の対象
FIXED10="post-storage-service user-timeline-service social-graph-service text-service unique-id-service url-shorten-service user-mention-service user-service media-service media-frontend"
parse(){ local p=$1 u=0 c=0; [[ $p =~ ^U([0-9]+) ]] && u=${BASH_REMATCH[1]}; [[ $p =~ C([0-9]+)$ ]] && c=${BASH_REMATCH[1]}; echo "$u $c"; }

mkdir -p "$OUT/k6" "$OUT/setup" "$OUT/cpufreq" "$OUT/pods"
exec > >(tee -a "$OUT/run.log") 2>&1
bom(){ [ -s "$1" ] || { printf '\xef\xbb\xbf' > "$1"; echo "$2" >> "$1"; }; }
bom "$OUT/phases.csv" "cycle,arm,phase,label,t_start,t_end,k6_start_ms,k6_summary_ms,detail"
bom "$OUT/replicas-check.csv" "cycle,arm,time,deploy,spec_replicas,ready_replicas,expected,hpa_count,ok"
bom "$OUT/restarts.csv" "cycle,arm,order,point,when,pod_container,restarts,t_unix"
bom "$OUT/memstats.csv" "cycle,arm,label,time,curr_items,bytes_MB,limit_MB,get_hits,get_misses,evictions"
mkdir -p "$OUT/events"
bom "$OUT/arm-checks.csv" "cycle,arm,time,when,expected_replicas,result"
bom "$OUT/hpa-timeline.csv" "t_unix,time,cycle,arm,order,mix,deploy,spec_replicas,ready_replicas,hpa_exists,hpa_current,hpa_desired,util_nginx,util_compose,util_htl,pending_pods,pending_ns_total"
CYC=0; ARM=-
echo "================ RUN_COLOC START $(date -Is) cycles=$CYCLE_START..$(( CYCLE_START + CYCLES - 1 )) arms_odd=[$ARMS_ODD] mixes=[$MIXES] start_replicas=$START_REPLICAS warm=${WARM}s meas=${MEAS}s prefill=$PREFILL prewarm=${PREWARM}s@U$PREWARM_U seed=$SEED manifest=$MANIFEST no_turbo=$(cat /sys/devices/system/cpu/intel_pstate/no_turbo) commit=$(git -C $D rev-parse --short HEAD 2>/dev/null)$(git -C $D diff --quiet -- . 2>/dev/null || echo +未コミットの変更あり) ================"
for f in setup_rho.sh rho.js k6-job.tmpl.yaml memstats.py; do cmp -s "$D/$f" "$RHO/$f" && echo "  $f = rho-sn と同一" || echo "  !! $f は rho-sn と違う"; done
echo "  sha256 (起動時のファイルの中身。結果の再現・取り違え確認用):"
sha256sum "$D"/PLAN-v2.md "$D"/*.py "$D"/*.yaml "$D"/*.json "$D"/*.sh "$D"/rho.js 2>/dev/null | sed 's|/home/mizuki/ダウンロード/DeathStarBench/rendered/||'

REC_PID=""
stop(){ echo "!! $1 → 止める"; kubectl delete job k6rho -n $NS --ignore-not-found >/dev/null 2>&1; [ -n "$REC_PID" ] && kill $REC_PID 2>/dev/null; echo "DONE (中止) $(date -Is)"; exit 1; }
phase(){ echo "$CYC,$ARM,$1,$2,$3,$4,${5:-},${6:-},\"${7:-}\"" >> "$OUT/phases.csv"; }

# ---- 記録係: REC_INTERVAL 秒ごとに HPA・Deployment・Pod の状態を hpa-timeline.csv へ。ラベルは $OUT/.label (cycle,arm,order,mix) ----
echo ",,,idle" > "$OUT/.label"
recorder(){ while :; do
    kubectl get hpa,deploy,pods -n $NS -o json 2>/dev/null | python3 "$D/hpa_sample.py" "$(cat "$OUT/.label" 2>/dev/null)" >> "$OUT/hpa-timeline.csv" 2>/dev/null
    sleep $REC_INTERVAL; done; }
recorder & REC_PID=$!
trap '[ -n "$REC_PID" ] && kill $REC_PID 2>/dev/null' EXIT

# ---- Prometheus への問い合わせ用 Pod (run_rho.sh と同じ) ----
PROMQ_NS=sn-tools
ensure_promq(){ [ "$(kubectl get pod promq -n $PROMQ_NS -o jsonpath='{.status.phase}' 2>/dev/null)" = Running ] && return
  kubectl get ns $PROMQ_NS >/dev/null 2>&1 || kubectl create namespace $PROMQ_NS >/dev/null
  kubectl delete pod promq -n $PROMQ_NS --ignore-not-found >/dev/null 2>&1
  kubectl run promq -n $PROMQ_NS --image=curlimages/curl:latest --restart=Never --command -- sleep 864000 >/dev/null 2>&1
  for i in $(seq 1 30); do [ "$(kubectl get pod promq -n $PROMQ_NS -o jsonpath='{.status.phase}' 2>/dev/null)" = Running ] && return; sleep 2; done
  echo "  !! promq が Running にならない"; }

posts(){ kubectl exec -n $NS deploy/post-storage-mongodb -- mongo --quiet --eval 'print(db.getSiblingDB("post").post.count())' 2>/dev/null | tail -1; }
# post-storage-memcached の stats (rho-sn/memstats.py の写しを port-forward 11211 経由で。点の前後)
mstat(){ (kubectl port-forward -n $NS deploy/post-storage-memcached 11211:11211 > "$OUT/pf-mc.log" 2>&1 &); sleep 3
  local l; l=$(python3 "$D/memstats.py" "$1" 2>/dev/null) && echo "$CYC,$ARM,$l" >> "$OUT/memstats.csv"
  ps -eo pid,args | awk '/[k]ubectl port-forward -n sn-test deploy\/post-storage-memcached/{print $1}' | xargs -r kill; }
# 各 Pod × コンテナの再起動回数 (run_rho.sh の rcount をコンテナ単位にした。同居 Pod はコンテナが 2 つあるため)
rcount(){ kubectl get pods -n $NS -o jsonpath='{range .items[*]}{.metadata.name}{" "}{range .status.containerStatuses[*]}{.name}{"="}{.restartCount}{" "}{end}{"\n"}{end}' 2>/dev/null \
  | grep -v '^k6rho' | awk -v c=$CYC -v a=$ARM -v o=$1 -v p=$2 -v w=$3 -v t=$(date +%s) '{for(i=2;i<=NF;i++){split($i,x,"="); print c","a","o","p","w","$1"/"x[1]","x[2]","t}}' >> "$OUT/restarts.csv"; }

# ---- k6 を 1 回流す (run_rho.sh の job と同じ): job <ログ名> <U> <C> <WARM> <MEAS> → K6S・K6E・SUM・K6OK ----
job(){ local log="$OUT/k6/$1.log" lim=$(( $4 + $5 + 300 )) t0=$(date +%s)
  kubectl delete job k6rho -n $NS --ignore-not-found --wait=true >/dev/null
  sed -e "s/__U__/$2/" -e "s/__C__/$3/" -e "s/__WARM__/$4/" -e "s/__MEAS__/$5/" "$D/k6-job.tmpl.yaml" | kubectl apply -n $NS -f - >/dev/null
  K6OK=1
  until [ -n "$(kubectl get job k6rho -n $NS -o jsonpath='{.status.succeeded}{.status.failed}' 2>/dev/null)" ]; do
    [ $(( $(date +%s) - t0 )) -gt $lim ] && { K6OK=0; echo "  !! k6 が ${lim}s で終わらない"; break; }; sleep 5; done
  kubectl logs -n $NS job/k6rho > "$log" 2>&1
  K6S=$(grep -o '@@@K6_START@@@ [0-9]*' "$log" | head -1 | awk '{print $2}')
  SUM=$(grep -o '@@@K6_SUMMARY@@@ .*' "$log" | head -1 | cut -d' ' -f2-)
  K6E=$(echo "$SUM" | grep -o '"k6_summary_ms":[0-9]*' | cut -d: -f2)
  kubectl delete job k6rho -n $NS --ignore-not-found --wait=true >/dev/null; }

fill(){ local i need t0; for i in 1 2 3; do need=$(( PREFILL - $(posts) )); [ "$need" -le 0 ] && break
    t0=$(date +%s); job "c$CYC-fill$i" 0 $FILL_RATE 0 $(( need / FILL_RATE + 1 ))
    phase fill "fill$i" $t0 $(date +%s) "$K6S" "$K6E" "need=$need"; echo "  投入 $i: $(date -Is) need=$need $SUM"; done
  local p=$(posts); [ "${p:-0}" -ge $(( PREFILL * 95 / 100 )) ] || stop "投稿が ${p:-?} 件で $PREFILL 件の 95% に届かない"; }

# ---- 全部 1 台・HPA 無しの確認 (立て直し直後。N・C・H も 1 台、他の 10 サービスも 1 台) ----
check_fixed(){ local ok=1 hpa n s r
  hpa=$(kubectl get hpa -n $NS --no-headers 2>/dev/null | grep -c .)
  while read -r n s r; do [ -z "$n" ] && continue; [ "$r" = "<none>" ] && r=0
    local o=1; [ "$s" = 1 ] && [ "$r" = 1 ] && [ "$hpa" = 0 ] || { o=0; ok=0; }
    echo "$CYC,$ARM,$(date -Is),$n,$s,$r,1,$hpa,$o" >> "$OUT/replicas-check.csv"
  done < <(kubectl get deploy -n $NS --no-headers -o custom-columns=N:.metadata.name,S:.spec.replicas,R:.status.readyReplicas 2>/dev/null)
  [ "$ok" = 1 ] || stop "全部 1 台・HPA 無しが確認できない (replicas-check.csv)"; }
# 点の始め・切り替え後: 10 サービスが 1 台のまま (N・C・H は別に check_arm で見る)
check_fixed10(){ local d s r bad=""
  for d in $FIXED10; do s=$(kubectl get deploy/$d -n $NS -o jsonpath='{.spec.replicas}'); r=$(kubectl get deploy/$d -n $NS -o jsonpath='{.status.readyReplicas}')
    [ "$s" = 1 ] && [ "${r:-0}" = 1 ] || bad="$bad $d($s/${r:-0})"; done
  [ -z "$bad" ] || stop "1 台固定のサービスが 1 台でない:$bad"; }

# ---- アームの状態確認: check_arm <arm> <n> <when> [待つ秒数]。check_arm.py (Ready・コンテナ数・Endpoints) + compose の疎通 (POST が 200) ----
compose_smoke(){ ensure_promq; local code
  code=$(kubectl exec -n sn-tools promq -- curl -s -o /dev/null -w '%{http_code}' -m 20 -X POST "http://nginx-thrift.$NS.svc.cluster.local:8080/wrk2-api/post/compose" \
    -d 'username=username_1&user_id=1&text=coloc-sn1-smoke&media_ids=["123456789012345678"]&media_types=["png"]&post_type=0' 2>/dev/null)
  echo "$code"; }
check_arm(){ local arm=$1 n=$2 when=$3 wait=${4:-300} t0=$(date +%s) res rc=1 code=""
  while :; do
    res=$(kubectl get pods,endpoints,deploy -n $NS -o json 2>/dev/null | python3 "$D/check_arm.py" $arm $n); rc=$?
    [ $rc = 0 ] && break
    [ $(( $(date +%s) - t0 )) -gt $wait ] && break; sleep 5; done
  # 疎通は最大 5 回まで 3 秒おきに試す (2026-12-14 smoke1 で、台数を戻した直後に compose が消えた home-timeline の Pod への
  # 古い接続を使って 1 回だけ 500 を返し中止になった。ログ「Failed to write home timeline to home-timeline-service」。失敗した接続は捨てられるので再試行で通る)
  if [ $rc = 0 ]; then local try codes=""; for try in 1 2 3 4 5; do code=$(compose_smoke); codes="$codes$code "; [ "$code" = 200 ] && break; sleep 3; done
    [ "$code" = 200 ] || { rc=1; res="compose の疎通 NG (HTTP $codes)"; }; [ "$try" -gt 1 ] && res="$res 疎通の試行=${codes% }"; fi
  echo "$CYC,$arm,$(date -Is),$when,$n,\"$res compose_http=$code\"" >> "$OUT/arm-checks.csv"
  echo "  アーム確認 [$when] $arm ×$n: $res (compose HTTP $code)"
  return $rc; }

# ---- アームの切り替え (どの状態からでも、まず sep の部品を揃えてから目的のアームにする。HPA は呼ぶ側で消してある) ----
#   sep           : N=sep 版 (1 コンテナ・1367m)、C・H の requests を 97m / 30m にして START 台、Service は元の Pod へ
#   coloc-compose : N に C のコンテナを足す (nginx-compose-coloc.yaml)、C は 0 台、Service compose-post-service を nginx-thrift の Pod へ、H は単独 (30m)
#   coloc-htl     : N に H のコンテナを足す (nginx-htl-coloc.yaml)、H は 0 台、Service home-timeline-service を nginx-thrift の Pod へ、C は単独 (97m)
#   apply は replicas: 1 を含む yaml なので、直後に必ず scale で START 台にする (同じ関数の中)
set_arm(){ local arm=$1 t0=$(date +%s); K="kubectl -n $NS"
  $K delete hpa --all >/dev/null 2>&1
  $K patch deploy compose-post-service --type=strategic --patch-file "$D/patch-compose-97m.json" >/dev/null || return 1
  $K patch deploy home-timeline-service --type=strategic --patch-file "$D/patch-htl-30m.json" >/dev/null || return 1
  case $arm in
    sep)
      $K apply -f "$D/nginx-thrift-sep.yaml" >/dev/null && $K apply -f "$D/compose-service-sep.yaml" >/dev/null && $K apply -f "$D/htl-service-sep.yaml" >/dev/null || return 1
      $K scale deploy/compose-post-service deploy/home-timeline-service deploy/nginx-thrift --replicas=$START_REPLICAS >/dev/null || return 1;;
    coloc-compose)
      $K apply -f "$D/nginx-compose-coloc.yaml" >/dev/null && $K apply -f "$D/compose-service-coloc.yaml" >/dev/null && $K apply -f "$D/htl-service-sep.yaml" >/dev/null || return 1
      $K scale deploy/nginx-thrift deploy/home-timeline-service --replicas=$START_REPLICAS >/dev/null && $K scale deploy/compose-post-service --replicas=0 >/dev/null || return 1;;
    coloc-htl)
      $K apply -f "$D/nginx-htl-coloc.yaml" >/dev/null && $K apply -f "$D/htl-service-coloc.yaml" >/dev/null && $K apply -f "$D/compose-service-sep.yaml" >/dev/null || return 1
      $K scale deploy/nginx-thrift deploy/compose-post-service --replicas=$START_REPLICAS >/dev/null && $K scale deploy/home-timeline-service --replicas=0 >/dev/null || return 1;;
  esac
  for d in nginx-thrift compose-post-service home-timeline-service; do $K rollout status deploy/$d --timeout=300s >/dev/null 2>&1 || true; done
  check_arm $arm $START_REPLICAS "switch" 300; local rc=$?
  phase switch "to $arm" $t0 $(date +%s) "" "" "rc=$rc"; return $rc; }

# ---- 点の始め: HPA を全部消し、N・C・H をアームに応じて START 台に戻して Ready・Endpoints を確認 ----
prep_point(){ local arm=$1 K="kubectl -n $NS"
  $K delete hpa --all >/dev/null 2>&1
  case $arm in
    sep) $K scale deploy/nginx-thrift deploy/compose-post-service deploy/home-timeline-service --replicas=$START_REPLICAS >/dev/null;;
    coloc-compose) $K scale deploy/nginx-thrift deploy/home-timeline-service --replicas=$START_REPLICAS >/dev/null;;
    coloc-htl) $K scale deploy/nginx-thrift deploy/compose-post-service --replicas=$START_REPLICAS >/dev/null;;
  esac
  check_arm $arm $START_REPLICAS "point-start" 300 || stop "点の始めの台数戻し・Endpoints が揃わない ($arm)"
  check_fixed10; }

hpa_file(){ case $1 in sep) echo hpa-sep.yaml;; coloc-compose) echo hpa-coloc-compose.yaml;; coloc-htl) echo hpa-coloc-htl.yaml;; esac; }

run_point(){ local order=$1 pt=$2 uc u c pb pa t0
  uc=$(parse "$pt"); u=${uc% *}; c=${uc#* }
  [ "$(cat /sys/devices/system/cpu/intel_pstate/no_turbo)" = 1 ] || stop "周波数の固定が外れている (no_turbo != 1)"
  echo "==== [cyc$CYC][$ARM] $order/$(echo $MIXES | wc -w) $pt (U=$u C=$c 回/s) $(date -Is) ===="
  t0=$(date +%s)
  echo ",,,idle" > "$OUT/.label"          # 台数戻しの間は idle (窓の集計に混ぜない)
  prep_point $ARM
  echo "$CYC,$ARM,$order,$pt" > "$OUT/.label"
  pb=$(posts); mstat "c$CYC-$ARM-$order-$pt-before"; rcount "$order" "$pt" before
  kubectl apply -n $NS -f "$D/$(hpa_file $ARM)" >/dev/null || stop "HPA の apply に失敗 ($ARM)"
  job "c$CYC-$ARM-$(printf %02d $order)-$pt" $u $c $WARM $MEAS
  # 窓の終わり + 30 s まで待つ (Prometheus が窓の最後の記録を取り込むのを待つ)
  [ -n "$K6S" ] && while [ "$(date +%s)" -lt $(( K6S / 1000 + WARM + MEAS - 10 + 30 )) ]; do sleep 5; done
  ensure_promq
  pa=$(posts); mstat "c$CYC-$ARM-$order-$pt-after"; rcount "$order" "$pt" after
  # HPA の台数変更イベントと載らなかったイベントをこの点の分として保存 (namespace 全体の累積なので、前の点の分も入る。時刻で切り分ける)
  for rs in SuccessfulRescale FailedScheduling; do kubectl get events -n $NS --field-selector reason=$rs -o json > "$OUT/events/c$CYC-$ARM-$(printf %02d $order)-$pt-$rs.json" 2>/dev/null; done
  RESTARTED=$(awk -F, -v c=$CYC -v a=$ARM -v o=$order '$1==c && $2==a && $3==o {k=$6; if($5=="before") b[k]=$7; else if(k in b && $7!=b[k]) printf "%s(+%d) ", k, $7-b[k]}' "$OUT/restarts.csv") \
  python3 "$D/coloc_point.py" "$OUT" $CYC $ARM $order $pt $SEED $START_REPLICAS $u $c "$OUT/k6/c$CYC-$ARM-$(printf %02d $order)-$pt.log" "$pb" "$pa" $WARM $MEAS
  kubectl delete hpa --all -n $NS >/dev/null 2>&1; echo ",,,idle" > "$OUT/.label"
  phase point "$pt" $t0 $(date +%s) "$K6S" "$K6E" "order=$order k6_finished=$K6OK"; }

ensure_promq
for CYC in $(seq $CYCLE_START $(( CYCLE_START + CYCLES - 1 ))); do
  echo "################ CYCLE $CYC $(date -Is) ################"
  ARM=setup
  if [ $(( CYC % 2 )) = 1 ]; then arms=$ARMS_ODD; else arms=$(echo $ARMS_ODD | tr ' ' '\n' | tac | tr '\n' ' '); fi
  echo ",,,idle" > "$OUT/.label"
  # 立て直し
  t0=$(date +%s); sl="$OUT/setup/c$CYC.log"
  MANIFEST=$MANIFEST bash "$D/setup_rho.sh" > "$sl" 2>&1; rc=$?
  cp "$D/init-graph.log" "$OUT/setup/c$CYC-init-graph.log" 2>/dev/null
  for k in "delete ns" applied ready graph "SETUP OK"; do ts=$(grep -m1 "^$k " "$sl" | sed "s/^$k \([^ ]*\).*/\1/"); [ -n "$ts" ] && phase setup "$k" "" "$(date -d "$ts" +%s)"; done
  phase setup total $t0 $(date +%s) "" "" "rc=$rc"
  echo "  立て直し: $(grep -E '^(count|index|redis|SETUP)' "$sl" | tr '\n' ' ')"
  [ $rc = 0 ] && grep -q "SETUP OK" "$sl" || stop "立て直しの失敗 ($sl)"
  kubectl create configmap k6-rho -n $NS --from-file=rho.js="$D/rho.js" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
  check_fixed
  bash $CPUFREQ status > "$OUT/cpufreq/c$CYC-setup.txt" 2>&1
  [ "$(cat /sys/devices/system/cpu/intel_pstate/no_turbo)" = 1 ] || stop "周波数の固定が外れている (no_turbo != 1)"
  kubectl get pods -n $NS -o wide > "$OUT/pods/c$CYC-setup.txt" 2>&1
  fill
  t0=$(date +%s); job "c$CYC-prewarm" $PREWARM_U 0 0 $PREWARM
  phase prewarm "U$PREWARM_U" $t0 $(date +%s) "$K6S" "$K6E"; echo "  温め: $(date -Is) $SUM"
  for ARM in $arms; do
    echo "---- cyc$CYC アーム $ARM に切り替え $(date -Is) ----"
    set_arm $ARM || stop "アーム切り替えの失敗 (cyc$CYC → $ARM)"
    bash $CPUFREQ status > "$OUT/cpufreq/c$CYC-$ARM.txt" 2>&1
    kubectl get pods -n $NS -o wide > "$OUT/pods/c$CYC-$ARM.txt" 2>&1
    kubectl get deploy nginx-thrift compose-post-service home-timeline-service -n $NS -o yaml > "$OUT/pods/c$CYC-$ARM-deploy.yaml" 2>&1
    mlist=$(python3 -c "import random,sys; p=sys.argv[1].split(); random.Random('%s-%s-%s' % tuple(sys.argv[2:5])).shuffle(p); print(' '.join(p))" "$MIXES" $SEED $CYC $ARM)
    echo "  順番 (seed=$SEED, cyc=$CYC, arm=$ARM): $mlist"
    i=0; for p in $mlist; do i=$((i+1)); run_point $i "$p"; done
  done
done
echo "DONE $(date -Is)"
