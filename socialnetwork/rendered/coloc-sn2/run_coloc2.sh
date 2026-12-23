#!/bin/bash
# coloc-sn2 の駆動 (2026-12-16 作成、coloc-sn1/run_coloc.sh を広げた)。計画は PLAN-*.md。起動はユーザの指示で行う。
# 何を測るか: SN の 5 組 (nginx+user-timeline / post-storage+user-timeline / compose+post-storage / compose+nginx / compose+user-timeline) を
#   3 つの同居アーム (pA・pB・pC、make_manifests.py) と分離 (sep) で HPA にかけ、5 配合の U (読み)・C (投稿) を流して、
#   窓の中の時間平均の台数・CPU・予約枠・ノード CPU・softirq などを録る (OB bundle-vs-loss2.sh の指標を全部写した。coloc_point.py)。
#   HPA は処理サービス 13 個すべて (吸収されて 0 台の Deployment を除く)。DB・キャッシュ・jaeger は 1 台固定・HPA 無し。
# 順番 (OB pdistk3sep3 → pdistk3pair3 と同じ): 先に分離を SEP_CYCLES サイクル、その後に同居を COLOC_CYCLES サイクル (同居アームの順はサイクルごとに回転)。
# 1 サイクル = 立て直し (setup_rho.sh、MANIFEST=base-c2.yaml) → 全部 1 台・HPA 無しを確認 → 投稿を PREFILL 件まで → 読み PREWARM_U を PREWARM 秒 (温め)
#   → アームごとに: 切り替え → 配合をシャッフルした順に点。
# 各点: 冷却待ち (CPU 温度 ≤ COOL_TEMP、最長 COOL_MAX_WAIT 秒。OB と同じ) → HPA を全部消す → 処理サービスを START 台に戻して確認 (台数・Endpoints・枠・疎通)
#   → HPA を apply → k6 (rho.js、CLOSE_EVERY=20) 慣らし WARM + 計測 MEAS → [慣らし直後に FailedScheduling を取る / 計測の中ほどで localhost の接続数を数える]
#   → 窓 [WARM+10, WARM+MEAS-10] を集計 (coloc_point.py) → HPA を消す。点の後の休みは無し (ユーザ 2026-12-16)。
# 止める条件 (DONE (中止) を書いて exit 1): 立て直しの失敗、全部 1 台・HPA 無しが確認できない、アーム切り替えの失敗、点の始めの台数戻しが 300 s で揃わない、
#   1 台固定のサービスが 1 台でない、周波数の固定が外れた (no_turbo != 1)、投稿が PREFILL の 95% に届かない、nginx の Lua の書き換えがマウントされていない。
# 使い方: OUT=<出力フォルダ> bash /home/mizuki/ダウンロード/DeathStarBench/rendered/coloc-sn2/run_coloc2.sh
#   環境変数: OUT (必須) PHASES="sep coloc" SEP_CYCLES=12 COLOC_CYCLES=3 COLOC_ARMS="pA pB pC" WARM=300 MEAS=300
#            MIXES="U400C100 U800C0 U0C200 U200C200 U800C50" START_REPLICAS=1 SEED=20261216 PREFILL=150000 FILL_RATE=400 PREWARM=240 PREWARM_U=400
#            COOL_TEMP=70 COOL_MAX_WAIT=600
set -u
D=$(cd "$(dirname "$0")" && pwd)
OUT=${OUT:?OUT (出力フォルダ) を指定する}
PHASES=${PHASES:-"sep coloc"}
SEP_CYCLES=${SEP_CYCLES:-12}
COLOC_CYCLES=${COLOC_CYCLES:-3}
COLOC_ARMS=${COLOC_ARMS:-"pA pB pC pD pE"}   # pD (compose+text)・pE (compose+unique-id) は 2026-12-17 に追加
WARM=${WARM:-300}
MEAS=${MEAS:-300}
MIXES=${MIXES:-"U400C100 U800C0 U0C200 U200C200 U800C50"}   # 2026-12-17 ユーザ「その5配合でいこう」(OB pdist-k3 と同じく片方が 0 の配合を含む。旧 U400C50 U400C200 U200C100 は外した)
START_REPLICAS=${START_REPLICAS:-1}
SEED=${SEED:-20261216}
PREFILL=${PREFILL:-150000}
FILL_RATE=${FILL_RATE:-400}
PREWARM=${PREWARM:-240}
PREWARM_U=${PREWARM_U:-400}
COOL_TEMP=${COOL_TEMP:-70}
COOL_MAX_WAIT=${COOL_MAX_WAIT:-600}
SMOKE_TRIES=${SMOKE_TRIES:-60}
REBUILD_EACH_ARM=${REBUILD_EACH_ARM:-0}   # 1 = 同居のサイクルでもアームごとに立て直す (アヌビス 2026-12-16 の 1-4: 投稿の蓄積を分離と揃える)
MANIFEST=$D/base-c2.yaml
ARMSJ=$D/arms.json
NS=sn-test
RHO=/home/mizuki/ダウンロード/DeathStarBench/rendered/rho-sn
CPUFREQ=/home/mizuki/ダウンロード/msa/km2/experiments/shared/cpufreq.sh
REC_INTERVAL=15
K6_WANT=$(grep -o 'sha256:[0-9a-f]*' "$D/k6-job.tmpl.yaml" | head -1)
LOGIC=$(python3 -c "import json,sys; print(' '.join(json.load(open(sys.argv[1]))['logic']))" "$ARMSJ")
absorbed(){ python3 -c "import json,sys; print(' '.join(json.load(open(sys.argv[1]))['arms'][sys.argv[2]]['absorbed']))" "$ARMSJ" "$1"; }
alive(){ local ab=" $(absorbed $1) " d out=""; for d in $LOGIC; do [[ $ab == *" $d "* ]] || out="$out $d"; done; echo $out; }
parse(){ local p=$1 u=0 c=0; [[ $p =~ ^U([0-9]+) ]] && u=${BASH_REMATCH[1]}; [[ $p =~ C([0-9]+)$ ]] && c=${BASH_REMATCH[1]}; echo "$u $c"; }

mkdir -p "$OUT/k6" "$OUT/setup" "$OUT/cpufreq" "$OUT/pods" "$OUT/events"
exec > >(tee -a "$OUT/run.log") 2>&1
bom(){ [ -s "$1" ] || { printf '\xef\xbb\xbf' > "$1"; echo "$2" >> "$1"; }; }
bom "$OUT/phases.csv" "phase,cycle,arm,step,label,t_start,t_end,k6_start_ms,k6_summary_ms,detail"
bom "$OUT/replicas-check.csv" "phase,cycle,arm,time,deploy,spec_replicas,ready_replicas,expected,hpa_count,ok"
bom "$OUT/restarts.csv" "phase,cycle,arm,order,point,when,pod_container,restarts,t_unix"
bom "$OUT/memstats.csv" "phase,cycle,arm,label,time,curr_items,bytes_MB,limit_MB,get_hits,get_misses,evictions"
bom "$OUT/arm-checks.csv" "phase,cycle,arm,time,when,expected_replicas,result"
bom "$OUT/hpa-timeline.csv" "t_unix,time,cycle,arm,order,mix,deploy,container,spec_replicas,ready_replicas,hpa_exists,hpa_current,hpa_desired,hpa_util_pct,pending_pods,pending_ns_total,ns_running_cores,ns_pending_cores"
PH=-; CYC=0; ARM=-
echo "================ RUN_COLOC2 START $(date -Is) phases=[$PHASES] sep_cycles=$SEP_CYCLES coloc_cycles=$COLOC_CYCLES coloc_arms=[$COLOC_ARMS] mixes=[$MIXES] start_replicas=$START_REPLICAS warm=${WARM}s meas=${MEAS}s prefill=$PREFILL prewarm=${PREWARM}s@U$PREWARM_U cool=${COOL_TEMP}℃/${COOL_MAX_WAIT}s smoke_tries=$SMOKE_TRIES rebuild_each_arm=$REBUILD_EACH_ARM seed=$SEED manifest=$MANIFEST k6=$K6_WANT no_turbo=$(cat /sys/devices/system/cpu/intel_pstate/no_turbo) ================"
for f in setup_rho.sh rho.js k6-job.tmpl.yaml memstats.py; do cmp -s "$D/$f" "$RHO/$f" && echo "  $f = rho-sn と同一" || echo "  !! $f は rho-sn と違う"; done
echo "  sha256 (起動時のファイルの中身):"
sha256sum "$D"/*.md "$D"/*.py "$D"/*.yaml "$D"/*.json "$D"/*.csv "$D"/*.sh "$D"/rho.js 2>/dev/null | sed 's|/home/mizuki/ダウンロード/DeathStarBench/rendered/||'

REC_PID=""
stop(){ echo "!! $1 → 止める"; kubectl delete job k6rho -n $NS --ignore-not-found >/dev/null 2>&1; [ -n "$REC_PID" ] && kill $REC_PID 2>/dev/null; echo "DONE (中止) $(date -Is)"; exit 1; }
phase(){ echo "$PH,$CYC,$ARM,$1,$2,$3,$4,${5:-},${6:-},\"${7:-}\"" >> "$OUT/phases.csv"; }

echo ",,,idle" > "$OUT/.label"
recorder(){ while :; do
    kubectl get hpa,deploy,pods -n $NS -o json 2>/dev/null | python3 "$D/hpa_sample.py" "$(cat "$OUT/.label" 2>/dev/null)" >> "$OUT/hpa-timeline.csv" 2>/dev/null
    sleep $REC_INTERVAL; done; }
recorder & REC_PID=$!
trap '[ -n "$REC_PID" ] && kill $REC_PID 2>/dev/null' EXIT

PROMQ_NS=sn-tools
ensure_promq(){ [ "$(kubectl get pod promq -n $PROMQ_NS -o jsonpath='{.status.phase}' 2>/dev/null)" = Running ] && return
  kubectl get ns $PROMQ_NS >/dev/null 2>&1 || kubectl create namespace $PROMQ_NS >/dev/null
  kubectl delete pod promq -n $PROMQ_NS --ignore-not-found >/dev/null 2>&1
  kubectl run promq -n $PROMQ_NS --image=curlimages/curl:latest --restart=Never --command -- sleep 864000 >/dev/null 2>&1
  for i in $(seq 1 30); do [ "$(kubectl get pod promq -n $PROMQ_NS -o jsonpath='{.status.phase}' 2>/dev/null)" = Running ] && return; sleep 2; done
  echo "  !! promq が Running にならない"; }

posts(){ kubectl exec -n $NS deploy/post-storage-mongodb -- mongo --quiet --eval 'print(db.getSiblingDB("post").post.count())' 2>/dev/null | tail -1; }
mstat(){ (kubectl port-forward -n $NS deploy/post-storage-memcached 11211:11211 > "$OUT/pf-mc.log" 2>&1 &); sleep 3
  local l; l=$(python3 "$D/memstats.py" "$1" 2>/dev/null) && echo "$PH,$CYC,$ARM,$l" >> "$OUT/memstats.csv"
  ps -eo pid,args | awk '/[k]ubectl port-forward -n sn-test deploy\/post-storage-memcached/{print $1}' | xargs -r kill; }
rcount(){ kubectl get pods -n $NS -o jsonpath='{range .items[*]}{.metadata.name}{" "}{range .status.containerStatuses[*]}{.name}{"="}{.restartCount}{" "}{end}{"\n"}{end}' 2>/dev/null \
  | grep -v '^k6rho' | awk -v ph=$PH -v c=$CYC -v a=$ARM -v o=$1 -v p=$2 -v w=$3 -v t=$(date +%s) '{for(i=2;i<=NF;i++){split($i,x,"="); print ph","c","a","o","p","w","$1"/"x[1]","x[2]","t}}' >> "$OUT/restarts.csv"; }

# ---- CPU 温度と冷却待ち (OB bundle-vs-loss2.sh の cpu_temp / cool_down と同じ) → COOL_WAIT・TEMP_START ----
cpu_temp(){ local m=0 f v; for f in /sys/class/hwmon/hwmon*/; do [ "$(cat ${f}name 2>/dev/null)" = coretemp ] || continue
  for v in $(cat ${f}temp*_input 2>/dev/null); do [ $(( v / 1000 )) -gt $m ] && m=$(( v / 1000 )); done; done
  [ $m -gt 0 ] && echo $m; }
cool_down(){ local t0=$(date +%s) t
  while :; do t=$(cpu_temp); [ -z "$t" ] && { echo "  (温度が読めないので冷却待ちなし)"; break; }
    [ "$t" -le "$COOL_TEMP" ] && break
    [ $(( $(date +%s) - t0 )) -ge "$COOL_MAX_WAIT" ] && { echo "  !! 冷却待ちが上限 ${COOL_MAX_WAIT}s に達した (${t}℃) のまま開始"; break; }
    sleep 10; done
  COOL_WAIT=$(( $(date +%s) - t0 )); TEMP_START=${t:-}; echo "  冷却待ち ${COOL_WAIT}s → ${TEMP_START}℃"; }

# ---- k6 を 1 回流す: job <ログ名> <U> <C> <WARM> <MEAS> → K6S・K6E・SUM・K6OK・K6IMG ----
job(){ local log="$OUT/k6/$1.log" lim=$(( $4 + $5 + 300 )) t0=$(date +%s)
  kubectl delete job k6rho -n $NS --ignore-not-found --wait=true >/dev/null
  sed -e "s/__U__/$2/" -e "s/__C__/$3/" -e "s/__WARM__/$4/" -e "s/__MEAS__/$5/" "$D/k6-job.tmpl.yaml" | kubectl apply -n $NS -f - >/dev/null
  K6OK=1
  until [ -n "$(kubectl get job k6rho -n $NS -o jsonpath='{.status.succeeded}{.status.failed}' 2>/dev/null)" ]; do
    [ $(( $(date +%s) - t0 )) -gt $lim ] && { K6OK=0; echo "  !! k6 が ${lim}s で終わらない"; break; }; sleep 5; done
  kubectl logs -n $NS job/k6rho > "$log" 2>&1
  K6IMG=$(kubectl get pods -n $NS -l job-name=k6rho -o jsonpath='{.items[0].status.containerStatuses[0].imageID}' 2>/dev/null)
  K6S=$(grep -o '@@@K6_START@@@ [0-9]*' "$log" | head -1 | awk '{print $2}')
  SUM=$(grep -o '@@@K6_SUMMARY@@@ .*' "$log" | head -1 | cut -d' ' -f2-)
  K6E=$(echo "$SUM" | grep -o '"k6_summary_ms":[0-9]*' | cut -d: -f2)
  kubectl delete job k6rho -n $NS --ignore-not-found --wait=true >/dev/null; }

fill(){ local i need t0; for i in 1 2 3; do need=$(( PREFILL - $(posts) )); [ "$need" -le 0 ] && break
    t0=$(date +%s); job "$PH-c$CYC-fill$i" 0 $FILL_RATE 0 $(( need / FILL_RATE + 1 ))
    phase fill "fill$i" $t0 $(date +%s) "$K6S" "$K6E" "need=$need"; echo "  投入 $i: $(date -Is) need=$need $SUM"; done
  local p=$(posts); [ "${p:-0}" -ge $(( PREFILL * 95 / 100 )) ] || stop "投稿が ${p:-?} 件で $PREFILL 件の 95% に届かない"; }

check_fixed(){ local ok=1 hpa n s r
  hpa=$(kubectl get hpa -n $NS --no-headers 2>/dev/null | grep -c .)
  while read -r n s r; do [ -z "$n" ] && continue; [ "$r" = "<none>" ] && r=0
    local o=1; [ "$s" = 1 ] && [ "$r" = 1 ] && [ "$hpa" = 0 ] || { o=0; ok=0; }
    echo "$PH,$CYC,$ARM,$(date -Is),$n,$s,$r,1,$hpa,$o" >> "$OUT/replicas-check.csv"
  done < <(kubectl get deploy -n $NS --no-headers -o custom-columns=N:.metadata.name,S:.spec.replicas,R:.status.readyReplicas 2>/dev/null)
  [ "$ok" = 1 ] || stop "全部 1 台・HPA 無しが確認できない (replicas-check.csv)"; }
# DB・キャッシュ・jaeger (処理サービス以外) が 1 台のまま
check_db(){ local n s r bad="" lg=" $LOGIC "
  while read -r n s r; do [ -z "$n" ] && continue; [[ $lg == *" $n "* ]] && continue; [ "$r" = "<none>" ] && r=0
    [ "$s" = 1 ] && [ "$r" = 1 ] || bad="$bad $n($s/$r)"; done < <(kubectl get deploy -n $NS --no-headers -o custom-columns=N:.metadata.name,S:.spec.replicas,R:.status.readyReplicas 2>/dev/null)
  [ -z "$bad" ] || stop "1 台固定のサービスが 1 台でない:$bad"; }

ensure_promq
smoke_http(){ ensure_promq; local u="http://nginx-thrift.$NS.svc.cluster.local:8080"
  if [ "$1" = compose ]; then kubectl exec -n sn-tools promq -- curl -s -o /dev/null -w '%{http_code}' -m 20 -X POST "$u/wrk2-api/post/compose" \
      -d 'username=username_1&user_id=1&text=coloc-sn2-smoke&media_ids=["123456789012345678"]&media_types=["png"]&post_type=0' 2>/dev/null
  else kubectl exec -n sn-tools promq -- curl -s -o /dev/null -w '%{http_code}' -m 20 "$u/wrk2-api/user-timeline/read?user_id=1&start=0&stop=10" 2>/dev/null; fi; }
# check_arm <arm> <n> <when> [待つ秒数]: check_arm.py (台数・コンテナ・Service・Endpoints・枠) + 投稿と読みの疎通 (200) → FRAMES_OK
check_arm(){ local arm=$1 n=$2 when=$3 wait=${4:-300} t0=$(date +%s) res rc=1 cc="" rcd="" try
  while :; do
    res=$(kubectl get pods,endpoints,deploy,svc -n $NS -o json 2>/dev/null | python3 "$D/check_arm.py" "$ARMSJ" $arm $n); rc=$?
    [ $rc = 0 ] && break
    [ $(( $(date +%s) - t0 )) -gt $wait ] && break; sleep 5; done
  FRAMES_OK=$(echo "$res" | grep -o 'frames_ok=[01]' | tail -1 | cut -d= -f2)
  if [ $rc = 0 ]; then
    # 2026-12-16 smoke1 で中止: 台数を 3→1 に戻した直後、user-timeline の C++ の接続の溜め置きに消えた post-storage の Pod への接続が
    #   残っていて、読みが 5 回続けて 500 (ログ「Failed to read posts from post-storage-service」)。失敗した接続は 1 回ごとに捨てられるので、
    #   溜め置きの本数ぶん試せば通る。SMOKE_TRIES 回 (既定 60) まで 1 秒おきに試し、試した回数を残す。
    local nc=0 nr=0
    for try in $(seq 1 $SMOKE_TRIES); do nc=$try; cc=$(smoke_http compose); [ "$cc" = 200 ] && break; sleep 1; done
    for try in $(seq 1 $SMOKE_TRIES); do nr=$try; rcd=$(smoke_http read); [ "$rcd" = 200 ] && break; sleep 1; done
    res="$res 疎通の試行 投稿=$nc 読み=$nr"
    [ "$cc" = 200 ] && [ "$rcd" = 200 ] || { rc=1; res="$res 疎通 NG"; }; fi
  echo "$PH,$CYC,$arm,$(date -Is),$when,$n,\"$res compose_http=$cc read_http=$rcd\"" >> "$OUT/arm-checks.csv"
  echo "  アーム確認 [$when] $arm ×$n: $res (投稿 HTTP $cc / 読み HTTP $rcd)"
  return $rc; }
# nginx の Lua の書き換えが同居 Pod の中で効いているか (マウントされたファイルに 127.0.0.1 があるか)
check_lua(){ local arm=$1 f p bad=""
  for f in $(python3 -c "import json,sys; print(' '.join(x['via'][4:] for x in json.load(open(sys.argv[1]))['arms'][sys.argv[2]]['localhost'] if x['via'].startswith('lua:')))" "$ARMSJ" $arm); do
    for p in $(kubectl get pods -n $NS -l service=nginx-thrift -o jsonpath='{.items[*].metadata.name}'); do
      kubectl exec -n $NS $p -c nginx-thrift -- grep -q '"127.0.0.1", 9090' /usr/local/openresty/nginx/lua-scripts/wrk2-api/$f 2>/dev/null || bad="$bad $p:$f"; done; done
  [ -z "$bad" ] || stop "nginx の Lua の書き換えが効いていない:$bad"; [ -n "${f:-}" ] && echo "  Lua の書き換え確認 OK ($arm)"; return 0; }
# localhost の接続数: 同居 Pod の中の /proc/net/tcp で、宛先 127.0.0.1:<port> の ESTABLISHED を Pod 全部で数える → "host:guest:port:本数"
count_local(){ local arm=$1 out="" h g p hex n pod c
  while read -r h g p; do [ -z "$h" ] && continue; hex=$(printf '%04X' $p); n=0
    c=$( [ "$h" = nginx-thrift ] && echo nginx-thrift || echo $h )
    for pod in $(kubectl get pods -n $NS -l service=$h -o jsonpath='{.items[*].metadata.name}'); do
      n=$(( n + $(kubectl exec -n $NS $pod -c $c -- cat /proc/net/tcp 2>/dev/null | awk -v t="0100007F:$hex" '$3==t && $4=="01"' | wc -l) )); done
    out="$out $h:$g:$p:$n"; done < <(python3 -c "import json,sys; [print(x['host'],x['guest'],x['port']) for x in json.load(open(sys.argv[1]))['arms'][sys.argv[2]]['localhost']]" "$ARMSJ" $arm)
  echo $out; }

# ---- アームの切り替え: まず分離の部品 (sep-restore.yaml) に戻し、同居アームならその差分を apply。吸収された側は 0 台、他の処理サービスは START 台 ----
set_arm(){ local arm=$1 t0=$(date +%s) K="kubectl -n $NS" d
  $K delete hpa --all >/dev/null 2>&1
  $K apply -f "$D/sep-restore.yaml" >/dev/null || return 1
  [ $arm != sep ] && { $K apply -f "$D/arm-$arm.yaml" >/dev/null || return 1; }
  for d in $(absorbed $arm); do $K scale deploy/$d --replicas=0 >/dev/null || return 1; done
  $K scale $(for d in $(alive $arm); do echo deploy/$d; done) --replicas=$START_REPLICAS >/dev/null || return 1
  for d in $(alive $arm); do $K rollout status deploy/$d --timeout=300s >/dev/null 2>&1 || true; done
  check_arm $arm $START_REPLICAS switch 300; local rc=$?
  [ $rc = 0 ] && check_lua $arm
  phase switch "to $arm" $t0 $(date +%s) "" "" "rc=$rc"; return $rc; }

prep_point(){ local arm=$1 K="kubectl -n $NS"
  $K delete hpa --all >/dev/null 2>&1
  $K scale $(for d in $(alive $arm); do echo deploy/$d; done) --replicas=$START_REPLICAS >/dev/null
  check_arm $arm $START_REPLICAS point-start 300 || stop "点の始めの台数戻し・Endpoints・疎通が揃わない ($arm)"
  check_db; }

run_point(){ local order=$1 pt=$2 uc u c pb pa t0 tag side
  uc=$(parse "$pt"); u=${uc% *}; c=${uc#* }
  [ "$(cat /sys/devices/system/cpu/intel_pstate/no_turbo)" = 1 ] || stop "周波数の固定が外れている (no_turbo != 1)"
  echo "==== [$PH cyc$CYC][$ARM] $order/$(echo $MIXES | wc -w) $pt (U=$u C=$c 回/s) $(date -Is) ===="
  t0=$(date +%s); tag="$PH-c$CYC-$ARM-$(printf %02d $order)-$pt"
  echo ",,,idle" > "$OUT/.label"
  cool_down
  prep_point $ARM
  echo "$CYC,$ARM,$order,$pt" > "$OUT/.label"
  pb=$(posts); mstat "$tag-before"; rcount "$order" "$pt" before
  kubectl apply -n $NS -f "$D/hpa-$ARM.yaml" >/dev/null || stop "HPA の apply に失敗 ($ARM)"
  # 横で動かす: 慣らしの直後に FailedScheduling を取る (イベントの保持 5 分で消える分を補う。OB と同じ) / 計測の中ほどで localhost の接続数を数える
  rm -f "$OUT/.loc"
  ( sleep $(( WARM + 15 )); kubectl get events -n $NS --field-selector reason=FailedScheduling -o json > "$OUT/events/$tag-FailedScheduling-early.json" 2>/dev/null
    sleep $(( MEAS / 2 - 15 )); count_local $ARM > "$OUT/.loc" ) & side=$!
  job "$tag" $u $c $WARM $MEAS
  wait $side 2>/dev/null
  [ -n "$K6S" ] && while [ "$(date +%s)" -lt $(( K6S / 1000 + WARM + MEAS - 10 + 30 )) ]; do sleep 5; done
  ensure_promq
  pa=$(posts); mstat "$tag-after"; rcount "$order" "$pt" after
  for rs in SuccessfulRescale FailedScheduling; do kubectl get events -n $NS --field-selector reason=$rs -o json > "$OUT/events/$tag-$rs.json" 2>/dev/null; done
  RESTARTED=$(awk -F, -v ph=$PH -v c=$CYC -v a=$ARM -v o=$order '$1==ph && $2==c && $3==a && $4==o {k=$7; if($6=="before") b[k]=$8; else if(k in b && $8!=b[k]) printf "%s(+%d) ", k, $8-b[k]}' "$OUT/restarts.csv") \
  FRAMES_OK=$FRAMES_OK COOL_WAIT=$COOL_WAIT TEMP_START=$TEMP_START K6_IMAGE_ID=$K6IMG K6_IMAGE_WANT=$K6_WANT LOCALHOST="$(cat "$OUT/.loc" 2>/dev/null)" \
  EARLY_FS="$OUT/events/$tag-FailedScheduling-early.json" \
  python3 "$D/coloc_point.py" "$OUT" "$ARMSJ" $PH $CYC $ARM $order $pt $SEED $START_REPLICAS $u $c "$OUT/k6/$tag.log" "$pb" "$pa" $WARM $MEAS
  kubectl delete hpa --all -n $NS >/dev/null 2>&1; echo ",,,idle" > "$OUT/.label"
  phase point "$pt" $t0 $(date +%s) "$K6S" "$K6E" "order=$order k6_finished=$K6OK"; }

rebuild(){ local tag=$1 t0 sl rc k ts arm_keep=$ARM
  ARM=setup; echo ",,,idle" > "$OUT/.label"
  t0=$(date +%s); sl="$OUT/setup/$tag.log"
  MANIFEST=$MANIFEST bash "$D/setup_rho.sh" > "$sl" 2>&1; rc=$?
  cp "$D/init-graph.log" "$OUT/setup/$tag-init-graph.log" 2>/dev/null
  for k in "delete ns" applied ready graph "SETUP OK"; do ts=$(grep -m1 "^$k " "$sl" | sed "s/^$k \([^ ]*\).*/\1/"); [ -n "$ts" ] && phase setup "$k" "" "$(date -d "$ts" +%s)"; done
  phase setup total $t0 $(date +%s) "" "" "rc=$rc"
  echo "  立て直し ($tag): $(grep -E '^(count|index|redis|SETUP)' "$sl" | tr '\n' ' ')"
  [ $rc = 0 ] && grep -q "SETUP OK" "$sl" || stop "立て直しの失敗 ($sl)"
  kubectl create configmap k6-rho -n $NS --from-file=rho.js="$D/rho.js" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
  check_fixed
  bash $CPUFREQ status > "$OUT/cpufreq/$tag-setup.txt" 2>&1
  [ "$(cat /sys/devices/system/cpu/intel_pstate/no_turbo)" = 1 ] || stop "周波数の固定が外れている (no_turbo != 1)"
  kubectl get pods -n $NS -o wide > "$OUT/pods/$tag-setup.txt" 2>&1
  kubectl get pods -n $NS -o jsonpath='{range .items[*]}{.metadata.name}{" "}{range .status.containerStatuses[*]}{.name}{"="}{.imageID}{" "}{end}{"\n"}{end}' > "$OUT/pods/$tag-images.txt" 2>&1
  fill
  t0=$(date +%s); job "$tag-prewarm" $PREWARM_U 0 0 $PREWARM
  phase prewarm "U$PREWARM_U" $t0 $(date +%s) "$K6S" "$K6E"; echo "  温め: $(date -Is) $SUM"
  ARM=$arm_keep; }   # 2026-12-17 smoke2 の中止の原因: ARM を setup のまま戻していなかった

run_cycle(){ local arms=$1 mlist i p first=1
  echo "################ [$PH] CYCLE $CYC $(date -Is) アーム: $arms ################"
  for ARM in $arms; do
    if [ $first = 1 ] || { [ $PH = coloc ] && [ "$REBUILD_EACH_ARM" = 1 ]; }; then rebuild "$PH-c$CYC-$ARM"; first=0; fi
    echo "---- [$PH cyc$CYC] アーム $ARM に切り替え $(date -Is) ----"
    set_arm $ARM || stop "アーム切り替えの失敗 ($PH cyc$CYC → $ARM)"
    bash $CPUFREQ status > "$OUT/cpufreq/$PH-c$CYC-$ARM.txt" 2>&1
    kubectl get pods -n $NS -o wide > "$OUT/pods/$PH-c$CYC-$ARM.txt" 2>&1
    kubectl get deploy,svc,cm -n $NS -o yaml > "$OUT/pods/$PH-c$CYC-$ARM-objects.yaml" 2>&1
    mlist=$(python3 -c "import random,sys; p=sys.argv[1].split(); random.Random('-'.join(sys.argv[2:6])).shuffle(p); print(' '.join(p))" "$MIXES" $SEED $PH $CYC $ARM)
    echo "  順番 (seed=$SEED, $PH, cyc=$CYC, arm=$ARM): $mlist"
    i=0; for p in $mlist; do i=$((i+1)); run_point $i "$p"; done
  done; }

for PH in $PHASES; do
  case $PH in
    sep) for CYC in $(seq 1 $SEP_CYCLES); do run_cycle sep; done;;
    coloc) read -r -a CA <<< "$COLOC_ARMS"; n=${#CA[@]}
      for CYC in $(seq 1 $COLOC_CYCLES); do arms=""; for ((j=0;j<n;j++)); do arms="$arms ${CA[$(( (j + CYC - 1) % n ))]}"; done; run_cycle "$arms"; done;;
    *) stop "PHASES に知らない名前: $PH";;
  esac
done
echo "DONE $(date -Is)"
