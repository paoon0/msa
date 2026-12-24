#!/bin/bash
# SN の ρ 計測の本番 (2026-12-08 作成)。OB の km2/experiments/rightsizing/measure-mix-cpu.sh と同じ形にした SN 版。
# 何を測るか: 全サービス 1 台固定 / 2 台固定 (HPA 無し) で、U (ある人の投稿一覧の読み) と C (投稿) の配合を変えた負荷を流し、
#   各コンテナの CPU [m] を録る。解析は PREREG.md (OB の analyze_rho2.py と同じ: D = c + β·U + ν·C、ρ = ν/β)。
# 設計 (12/07〜08 のユーザ決定。記録 ../warm-smoke/LAUNCH.md・../c200-smoke/LAUNCH.md・msa/km2/approach/related_work.md §9.33):
#   格子 = U 0/200/400/800 × C 0/50/100/200 回/s、(0,0) を除く 15 点。1 サイクル = 1 台の格子 + 2 台の格子 (奇数サイクル = 1 台が先、偶数 = 2 台が先)。
#   格子ごとに: 立て直し (setup_rho.sh = namespace ごと消して作り直し・社会グラフ投入・件数/索引/redis の確認)
#     → 台数を合わせる (13 サービスを scale、全部 Ready と HPA 0 件を確かめて記録) → 周波数固定の状態を保存
#     → 投稿を 15 万件まで入れる → 読みだけ U400 を 4 分 (memcached を温める) → 15 点をシャッフルした順に、各 k6 = 慣らし 60 s + 計測 180 s、休み無し。
#   CPU の計測窓 = k6 の開始 +70〜+230 s (OB と同じく計測 180 s の両端 10 s 内側)。窓の中の生の記録の差で出す (write_point.py)。
# アヌビス最終確認 (2026-12-08) の必須を入れた (ユーザ「2 1 obと同じにしてほしい 2〜8 して/obと同じように」):
#   1 点の名前に cycle・台数・順番を付け、k6 のログを上書きしない (k6/c<cyc>-r<台数>-<順番>-<点>.log)。CSV にも cycle,replicas,order,seed 列
#   2 段階ごとの時刻表 = $OUT/phases.csv (立て直しの内訳・scale・投入・温め・各点)。各点の窓の表は results-times.csv (OB と同じ)
#   3 台数の照合 = write_point.py が各点で Pod 数を期待台数と比べ、違えば status に書く
#   4 点を黙って落とさない = k6 や Prometheus が取れなくても行を残し、status に理由
#   5 除外規則は OB と同じ (PREREG.md): 窓の取りこぼしが目標 × 180 s の 1% 超の点、絞り 5% 超のサービス、要約が無い点
#   6 2 台の格子は 立て直し → scale → 13 サービスとも Ready が 2、HPA 0 件を確認 → 投入 → 温め。結果は replicas-check.csv
#   7 格子ごとに cpufreq.sh status の全文を cpufreq/ に保存。no_turbo が 1 でなければ止める
#   8 各点の前後の投稿数 (results.csv の posts_before / posts_after)
# 推奨 12 (ユーザ「12は念のため入れてほしい」): 各 Pod の再起動回数を点の前後で restarts.csv に。増えた点は point_status に restarted:...
# 止める条件 (DONE (中止) を書いて exit 1): 立て直しの失敗、台数が揃わない、HPA がある、周波数の固定が外れた、投稿が 15 万件の 95% に届かない。
#   点の失敗 (k6 が終わらない・要約が無い等) では止めず、status を残して次の点へ進む。
# 使い方: OUT=/home/mizuki/ダウンロード/DeathStarBench/rendered/rho-sn1 bash /home/mizuki/ダウンロード/DeathStarBench/rendered/rho-sn/run_rho.sh
#   (試しに短く回すとき: CYCLES=1 REPLICAS="1" POINTS="U400 C200" WARM=20 MEAS=60 PREWARM=60 PREFILL=20000 OUT=... )
set -u
D=$(cd "$(dirname "$0")" && pwd)
OUT=${OUT:?OUT (出力フォルダ) を指定する}
CYCLES=${CYCLES:-6}
CYCLE_START=${CYCLE_START:-1}
REPLICAS=${REPLICAS:-"1 2"}
U_LEVELS=${U_LEVELS:-"0 200 400 800"}
C_LEVELS=${C_LEVELS:-"0 50 100 200"}
WARM=${WARM:-60}
MEAS=${MEAS:-180}
PREFILL=${PREFILL:-150000}
FILL_RATE=${FILL_RATE:-400}
PREWARM=${PREWARM:-240}
PREWARM_U=${PREWARM_U:-400}
SEED=${SEED:-20261208}
MANIFEST=${MANIFEST:-sn-test-state3-nosave.yaml}
NS=sn-test
SCAL="nginx-thrift compose-post-service post-storage-service user-timeline-service home-timeline-service social-graph-service text-service unique-id-service url-shorten-service user-mention-service user-service media-service media-frontend"
CPUFREQ=/home/mizuki/ダウンロード/msa/km2/experiments/shared/cpufreq.sh
# 点の一覧 (U0C0 を除く)。名前は U<読み>C<投稿>、片方 0 なら U400 / C200 (スモークと同じ)
if [ -z "${POINTS:-}" ]; then POINTS=""; for u in $U_LEVELS; do for c in $C_LEVELS; do
  [ "$u$c" = 00 ] && continue; n=""; [ "$u" != 0 ] && n="U$u"; [ "$c" != 0 ] && n="${n}C$c"; POINTS="$POINTS $n"; done; done; fi
parse(){ local p=$1 u=0 c=0; [[ $p =~ ^U([0-9]+) ]] && u=${BASH_REMATCH[1]}; [[ $p =~ C([0-9]+)$ ]] && c=${BASH_REMATCH[1]}; echo "$u $c"; }

mkdir -p "$OUT/k6" "$OUT/setup" "$OUT/cpufreq" "$OUT/pods"
exec > >(tee -a "$OUT/run.log") 2>&1
bom(){ [ -s "$1" ] || { printf '\xef\xbb\xbf' > "$1"; echo "$2" >> "$1"; }; }
bom "$OUT/phases.csv" "cycle,replicas,phase,label,t_start,t_end,k6_start_ms,k6_summary_ms,detail"
bom "$OUT/replicas-check.csv" "cycle,replicas,time,deploy,spec_replicas,ready_replicas,expected,hpa_count,ok"
bom "$OUT/states.csv" "cycle,replicas,label,time,posts,home_timeline_redis,post_storage_mongodb,url_shorten_mongodb,user_timeline_mongodb,user_timeline_redis,post_storage_memcached"
bom "$OUT/restarts.csv" "cycle,replicas,order,point,when,pod,restarts,t_unix"
bom "$OUT/memstats.csv" "cycle,replicas,label,time,curr_items,bytes_MB,limit_MB,get_hits,get_misses,evictions"
echo "================ RUN_RHO START $(date -Is) cycles=$CYCLE_START..$(( CYCLE_START + CYCLES - 1 )) replicas=[$REPLICAS] points=[$POINTS] warm=${WARM}s meas=${MEAS}s prefill=$PREFILL prewarm=${PREWARM}s@U$PREWARM_U seed=$SEED manifest=$MANIFEST (HPA 無し) ================"
stop(){ echo "!! $1 → 止める"; kubectl delete job k6rho -n $NS --ignore-not-found >/dev/null 2>&1; echo "DONE (中止) $(date -Is)"; exit 1; }
phase(){ echo "$CYC,$REP,$1,$2,$3,$4,${5:-},${6:-},\"${7:-}\"" >> "$OUT/phases.csv"; }

# Prometheus への問い合わせは OB と同じく Pod "promq" (curlimages/curl) の中から curl で行う (2026-12-08 ユーザ「メトリクスの収集はOB同様にPodからの問い合わせにできない？」)。
#   OB は計測用の namespace (exp) に置いていたが、SN は格子ごとに sn-test を消すので、消えない別の namespace "sn-tools" に置く
#   (計測する namespace の外なので CPU の集計にも混ざらない)。無い・止まっていれば作り直す。問い合わせ本体は write_point.py
PROMQ_NS=sn-tools
ensure_promq(){ [ "$(kubectl get pod promq -n $PROMQ_NS -o jsonpath='{.status.phase}' 2>/dev/null)" = Running ] && return
  kubectl get ns $PROMQ_NS >/dev/null 2>&1 || kubectl create namespace $PROMQ_NS >/dev/null
  kubectl delete pod promq -n $PROMQ_NS --ignore-not-found >/dev/null 2>&1
  kubectl run promq -n $PROMQ_NS --image=curlimages/curl:latest --restart=Never --command -- sleep 864000 >/dev/null 2>&1
  for i in $(seq 1 30); do [ "$(kubectl get pod promq -n $PROMQ_NS -o jsonpath='{.status.phase}' 2>/dev/null)" = Running ] && return; sleep 2; done
  echo "  !! promq が Running にならない"; }

posts(){ kubectl exec -n $NS deploy/post-storage-mongodb -- mongo --quiet --eval 'print(db.getSiblingDB("post").post.count())' 2>/dev/null | tail -1; }
snap(){ local T=$(kubectl top pod -n $NS --no-headers 2>/dev/null) m=""
  for d in home-timeline-redis post-storage-mongodb url-shorten-mongodb user-timeline-mongodb user-timeline-redis post-storage-memcached; do
    m="$m,$(echo "$T" | awk -v d="^$d-" '$1 ~ d{gsub("Mi","",$3); print $3}')"; done
  echo "$CYC,$REP,$1,$(date -Is),$(posts)$m" >> "$OUT/states.csv"; echo "  状態 $1: $(tail -1 "$OUT/states.csv")"; }
mstat(){ (kubectl port-forward -n $NS deploy/post-storage-memcached 11211:11211 > "$OUT/pf-mc.log" 2>&1 &); sleep 3
  local l; l=$(python3 "$D/memstats.py" "$1" 2>/dev/null) && echo "$CYC,$REP,$l" >> "$OUT/memstats.csv"
  ps -eo pid,args | awk '/[k]ubectl port-forward -n sn-test deploy\/post-storage-memcached/{print $1}' | xargs -r kill; }

# 各 Pod の再起動回数 (推奨 12、ユーザ「12は念のため入れてほしい」): 点の前後に記録し、増えた Pod があれば write_point.py が status に書く
rcount(){ kubectl get pods -n $NS -o jsonpath='{range .items[*]}{.metadata.name}{" "}{range .status.containerStatuses[*]}{.restartCount}{end}{"\n"}{end}' 2>/dev/null \
  | grep -v '^k6rho' | awk -v c=$CYC -v r=$REP -v o=$1 -v p=$2 -v w=$3 -v t=$(date +%s) 'NF==2{print c","r","o","p","w","$1","$2","t}' >> "$OUT/restarts.csv"; }
# k6 を 1 回流す: job <ログ名> <U> <C> <WARM> <MEAS> → K6S (開始 ms)・K6E (要約 ms)・SUM (要約 JSON)・K6OK (1 = 終わった)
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
    t0=$(date +%s); job "c$CYC-r$REP-fill$i" 0 $FILL_RATE 0 $(( need / FILL_RATE + 1 ))
    phase fill "fill$i" $t0 $(date +%s) "$K6S" "$K6E" "need=$need"; echo "  投入 $i: $(date -Is) need=$need $SUM"; done
  local p=$(posts); [ "${p:-0}" -ge $(( PREFILL * 95 / 100 )) ] || stop "投稿が ${p:-?} 件で $PREFILL 件の 95% に届かない"; }

# 台数を合わせて確かめる (必須 6)
scale_check(){ local t0=$(date +%s) ok=1 d spec ready exp hpa
  for d in $SCAL; do kubectl scale deploy/$d -n $NS --replicas=$REP >/dev/null; done
  for d in $SCAL; do kubectl rollout status deploy/$d -n $NS --timeout=600s >/dev/null 2>&1 || true; done
  sleep 10
  hpa=$(kubectl get hpa -n $NS --no-headers 2>/dev/null | grep -c .)
  for d in $(kubectl get deploy -n $NS -o jsonpath='{.items[*].metadata.name}'); do
    spec=$(kubectl get deploy/$d -n $NS -o jsonpath='{.spec.replicas}'); ready=$(kubectl get deploy/$d -n $NS -o jsonpath='{.status.readyReplicas}')
    exp=1; case " $SCAL " in *" $d "*) exp=$REP;; esac
    local o=1; [ "$spec" = "$exp" ] && [ "${ready:-0}" = "$exp" ] && [ "$hpa" = 0 ] || { o=0; ok=0; }
    echo "$CYC,$REP,$(date -Is),$d,$spec,${ready:-0},$exp,$hpa,$o" >> "$OUT/replicas-check.csv"; done
  phase scale "replicas=$REP" $t0 $(date +%s) "" "" "hpa=$hpa ok=$ok"
  echo "  台数: $(kubectl get deploy -n $NS --no-headers | awk '{printf "%s=%s ",$1,$2}') HPA=$hpa"
  [ "$ok" = 1 ] || stop "台数が揃わない、または HPA がある (replicas-check.csv)"; }

run_point(){ local order=$1 pt=$2 uc u c pb pa t0
  uc=$(parse "$pt"); u=${uc% *}; c=${uc#* }
  echo "==== [cyc$CYC][×${REP}台] $order/$(echo $POINTS | wc -w) $pt (U=$u C=$c 回/s) $(date -Is) ===="
  pb=$(posts); mstat "c$CYC-r$REP-$order-$pt-before"; rcount "$order" "$pt" before; t0=$(date +%s)
  job "c$CYC-r$REP-$(printf %02d $order)-$pt" $u $c $WARM $MEAS
  # 窓の終わり + 30 s まで待つ (Prometheus が窓の最後の記録を取り込むのを待つ)
  [ -n "$K6S" ] && while [ "$(date +%s)" -lt $(( K6S / 1000 + WARM + MEAS - 10 + 30 )) ]; do sleep 5; done
  ensure_promq
  pa=$(posts); mstat "c$CYC-r$REP-$order-$pt-after"; rcount "$order" "$pt" after
  RESTARTED=$(awk -F, -v c=$CYC -v r=$REP -v o=$order '$1==c && $2==r && $3==o {k=$6; if($5=="before") b[k]=$7; else { if(!(k in b)) printf "%s(new) ", k; else if($7!=b[k]) printf "%s(+%d) ", k, $7-b[k] }}' "$OUT/restarts.csv") \
  python3 "$D/write_point.py" "$OUT/results" $CYC $REP $order $SEED "$pt" $u $c "$OUT/k6/c$CYC-r$REP-$(printf %02d $order)-$pt.log" "$pb" "$pa" $WARM $MEAS
  phase point "$pt" $t0 $(date +%s) "$K6S" "$K6E" "order=$order k6_finished=$K6OK"; }

ensure_promq
for CYC in $(seq $CYCLE_START $(( CYCLE_START + CYCLES - 1 ))); do
  echo "################ CYCLE $CYC $(date -Is) ################"
  if [ $(( CYC % 2 )) = 1 ]; then order=$REPLICAS; else order=$(echo $REPLICAS | tr ' ' '\n' | tac | tr '\n' ' '); fi
  for REP in $order; do
    echo "---- 格子 cyc$CYC × ${REP}台 $(date -Is) ----"
    # 立て直し
    t0=$(date +%s); sl="$OUT/setup/c$CYC-r$REP.log"
    MANIFEST=$MANIFEST bash "$D/setup_rho.sh" > "$sl" 2>&1; rc=$?
    cp "$D/init-graph.log" "$OUT/setup/c$CYC-r$REP-init-graph.log" 2>/dev/null
    for k in "delete ns" applied ready graph "SETUP OK"; do ts=$(grep -m1 "^$k " "$sl" | sed "s/^$k \([^ ]*\).*/\1/"); [ -n "$ts" ] && phase setup "$k" "" "$(date -d "$ts" +%s)"; done
    phase setup total $t0 $(date +%s) "" "" "rc=$rc"
    echo "  立て直し: $(grep -E '^(count|index|redis|SETUP)' "$sl" | tr '\n' ' ')"
    [ $rc = 0 ] && grep -q "SETUP OK" "$sl" || stop "立て直しの失敗 ($sl)"
    kubectl create configmap k6-rho -n $NS --from-file=rho.js="$D/rho.js" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
    scale_check
    # 周波数固定の状態 (必須 7)
    bash $CPUFREQ status > "$OUT/cpufreq/c$CYC-r$REP.txt" 2>&1
    [ "$(cat /sys/devices/system/cpu/intel_pstate/no_turbo)" = 1 ] || stop "周波数の固定が外れている (no_turbo != 1)"
    kubectl get pods -n $NS -o wide > "$OUT/pods/c$CYC-r$REP.txt" 2>&1
    snap "c$CYC-r$REP-init"
    fill; snap "c$CYC-r$REP-filled"
    t0=$(date +%s); job "c$CYC-r$REP-prewarm" $PREWARM_U 0 0 $PREWARM
    phase prewarm "U$PREWARM_U" $t0 $(date +%s) "$K6S" "$K6E"; echo "  温め: $(date -Is) $SUM"
    plist=$(python3 -c "import random,sys; p=sys.argv[1].split(); random.Random(int(sys.argv[2])*100+int(sys.argv[3])*10+int(sys.argv[4])).shuffle(p); print(' '.join(p))" "$POINTS" $SEED $CYC $REP)
    echo "  順番 (seed=$SEED*100+$CYC*10+$REP): $plist"
    i=0; for p in $plist; do i=$((i+1)); run_point $i "$p"; done
    snap "c$CYC-r$REP-end"
  done
done
echo "DONE $(date -Is)"
