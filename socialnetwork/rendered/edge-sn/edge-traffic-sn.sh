#!/bin/bash
# SN: サービスペアごとの通信量 (affinity = カプセル化込みのバイト量) を基準の負荷で実測する (2026-12-10 作成)。
# ユーザ「snのアフィニティは求められる？」→「試してみて」。Sock Shop の msa/sockshop/experiments/edge-traffic-ss.sh を写して SN に合わせた。
#   * 立て方は ρ 本計測 (../rho-sn/run_rho.sh) の 1 台の格子と同じ: setup_rho.sh で namespace ごと立て直し → 13 サービス 1 台・HPA 無しを確認
#     → 投稿 15 万件 → U400 で 240 s 温め。エフェメラルコンテナは消せないので、立て直しの後に足す (測定後の namespace には残る)。
#   * 各 Pod の eth0 を窓のあいだ tcpdump で丸ごと録り、edge_pairs_sn.py で数える (1 パケットは送り手の Pod でだけ数える)。
#   * 窓は k6 自身の開始時刻 (@@@K6_START@@@) から: 開始 + WARM + 10 (+1) 秒から MEAS − 20 秒 (ρ の CPU 窓と同じ内側の区間)。
#   * tcpdump は Pod の中で CPU を使うので、この測定の CPU は使わない (バイト数だけを見る)。
# 出力 ($OUT): results-edge-sn.csv (1 行 = 1 回 × 送り手 × 宛先 × プロトコル)、results-edge-sn-times.csv、run.log、k6/、setup/、
#   pcap/<ラベル>/<pod>.pcap (大きい)、ipmap.txt
# 使い方: OUT=/home/mizuki/ダウンロード/DeathStarBench/rendered/edge-sn bash /home/mizuki/ダウンロード/DeathStarBench/rendered/edge-sn/edge-traffic-sn.sh
set -u
E=$(cd "$(dirname "$0")" && pwd)
D=$E/../rho-sn
OUT=${OUT:-$E}
NS=sn-test
POINT=${POINT:-U400C100}
REPEATS=${REPEATS:-3}
WARM=${WARM:-60}
MEAS=${MEAS:-180}
PREFILL=${PREFILL:-150000}
FILL_RATE=${FILL_RATE:-400}
PREWARM=${PREWARM:-240}
PREWARM_U=${PREWARM_U:-400}
REST=${REST:-30}
SNAPLEN=${SNAPLEN:-96}
PROBE_IMG=${PROBE_IMG:-nicolaka/netshoot}
MANIFEST=${MANIFEST:-sn-test-state3-nosave.yaml}
SCAL="nginx-thrift compose-post-service post-storage-service user-timeline-service home-timeline-service social-graph-service text-service unique-id-service url-shorten-service user-mention-service user-service media-service media-frontend"
CSV=$OUT/results-edge-sn.csv; TIMES=$OUT/results-edge-sn-times.csv; MAP=$OUT/ipmap.txt
mkdir -p "$OUT/k6" "$OUT/setup" "$OUT/pcap"
exec > >(tee -a "$OUT/run.log") 2>&1
bom(){ [ -s "$1" ] || { printf '\xef\xbb\xbf' > "$1"; echo "$2" >> "$1"; }; }
bom "$CSV" "label,src,dst,proto,pkts,ip_bytes,payload_bytes"
bom "$TIMES" "label,point,k6_start,cap_from,cap_to,k6_meas_from,k6_meas_to,margin_start_s,margin_end_s,u_achieved,c_achieved,u_dropped_win,c_dropped_win,u_failed_rate_win,c_failed_rate_win"
echo "================ SN EDGE-TRAFFIC START $(date -Is) point=$POINT repeats=$REPEATS warm=${WARM}s meas=${MEAS}s prefill=$PREFILL prewarm=${PREWARM}s@U$PREWARM_U snaplen=$SNAPLEN manifest=$MANIFEST (1 台・HPA 無し) ================"
stop(){ echo "!! $1 → 止める"; kubectl delete job k6rho -n $NS --ignore-not-found >/dev/null 2>&1; echo "DONE (中止) $(date -Is)"; exit 1; }
parse(){ local p=$1 u=0 c=0; [[ $p =~ ^U([0-9]+) ]] && u=${BASH_REMATCH[1]}; [[ $p =~ C([0-9]+)$ ]] && c=${BASH_REMATCH[1]}; echo "$u $c"; }
posts(){ kubectl exec -n $NS deploy/post-storage-mongodb -- mongo --quiet --eval 'print(db.getSiblingDB("post").post.count())' 2>/dev/null | tail -1; }
# k6 を流して終わりまで待つ (run_rho.sh の job と同じ)。$6=1 なら待たずに戻る
job(){ local log="$OUT/k6/$1.log" lim=$(( $4 + $5 + 300 )) t0=$(date +%s)
  kubectl delete job k6rho -n $NS --ignore-not-found --wait=true >/dev/null
  sed -e "s/__U__/$2/" -e "s/__C__/$3/" -e "s/__WARM__/$4/" -e "s/__MEAS__/$5/" "$D/k6-job.tmpl.yaml" | kubectl apply -n $NS -f - >/dev/null
  [ "${6:-0}" = 1 ] && return
  job_wait "$1" $lim $t0; }
job_wait(){ local log="$OUT/k6/$1.log" lim=$2 t0=$3
  until [ -n "$(kubectl get job k6rho -n $NS -o jsonpath='{.status.succeeded}{.status.failed}' 2>/dev/null)" ]; do
    [ $(( $(date +%s) - t0 )) -gt $lim ] && { echo "  !! k6 が ${lim}s で終わらない"; break; }; sleep 5; done
  kubectl logs -n $NS job/k6rho > "$log" 2>&1
  SUM=$(grep -o '@@@K6_SUMMARY@@@ .*' "$log" | head -1 | cut -d' ' -f2-)
  kubectl delete job k6rho -n $NS --ignore-not-found --wait=true >/dev/null; }

# --- 立て直し・台数・投入・温め (run_rho.sh の 1 台の格子と同じ) ---
MANIFEST=$MANIFEST bash "$D/setup_rho.sh" > "$OUT/setup/setup.log" 2>&1 || stop "立て直しの失敗"
grep -q "SETUP OK" "$OUT/setup/setup.log" || stop "立て直しの失敗"
echo "  立て直し: $(grep -E '^(count|index|redis|SETUP)' "$OUT/setup/setup.log" | tr '\n' ' ')"
kubectl create configmap k6-rho -n $NS --from-file=rho.js="$D/rho.js" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
for d in $SCAL; do kubectl scale deploy/$d -n $NS --replicas=1 >/dev/null; done
for d in $SCAL; do kubectl rollout status deploy/$d -n $NS --timeout=600s >/dev/null 2>&1 || true; done
hpa=$(kubectl get hpa -n $NS --no-headers 2>/dev/null | grep -c .)
bad=$(kubectl get deploy -n $NS --no-headers | awk '$2!="1/1"' | wc -l)
echo "  台数: $(kubectl get deploy -n $NS --no-headers | awk '{printf "%s=%s ",$1,$2}') HPA=$hpa"
[ "$hpa" = 0 ] && [ "$bad" = 0 ] || stop "台数が揃わない、または HPA がある"
[ "$(cat /sys/devices/system/cpu/intel_pstate/no_turbo)" = 1 ] || stop "周波数の固定が外れている"
for i in 1 2 3; do need=$(( PREFILL - $(posts) )); [ "$need" -le 0 ] && break
  job "fill$i" 0 $FILL_RATE 0 $(( need / FILL_RATE + 1 )); echo "  投入 $i: $(date -Is) need=$need $SUM"; done
p=$(posts); echo "  投稿 $p 件"; [ "${p:-0}" -ge $(( PREFILL * 95 / 100 )) ] || stop "投稿が足りない"
job prewarm $PREWARM_U 0 0 $PREWARM; echo "  温め: $(date -Is) $SUM"

# --- 観測用のエフェメラルコンテナ ---
echo "---- 各 Pod に観測用のエフェメラルコンテナを追加 ($PROBE_IMG) ----"
PODS=($(kubectl get pods -n $NS -o jsonpath='{range .items[*]}{.metadata.name}{"\n"}{end}' | grep -v k6rho))
for p in "${PODS[@]}"; do
  kubectl debug -n $NS "$p" --image=$PROBE_IMG --profile=netadmin -c netprobe --attach=false -q -- sleep 21600 >/dev/null 2>&1 || echo "  !! debug 失敗: $p"
done
# 2026-12-10 1 回目: イメージ (約 130 MB) の取得が約 90 KB/s と遅く、10 分で起動 0/27 のまま中止した。待ちを 40 分に延ばした
for i in $(seq 1 240); do ready=0
  for p in "${PODS[@]}"; do case "$(kubectl get pod -n $NS "$p" -o jsonpath='{range .status.ephemeralContainerStatuses[?(@.name=="netprobe")]}{.state}{end}' 2>/dev/null)" in *running*) ready=$((ready+1));; esac; done
  [ "$ready" -eq "${#PODS[@]}" ] && break; sleep 10; done
echo "  起動 $ready/${#PODS[@]}"; [ "$ready" -eq "${#PODS[@]}" ] || stop "観測用コンテナが全部は起動しなかった"

# --- IP 対応表 (Pod IP → deploy 名、ClusterIP → Service 名、送り手判定用に pod:<名前> IP) ---
: > $MAP
kubectl get pods -n $NS -o jsonpath='{range .items[*]}{.status.podIP}{" "}{.metadata.name}{"\n"}{end}' | grep -v '^ ' | \
  while read ip pod; do echo "$ip $(echo $pod | sed -E 's/-[a-z0-9]{8,10}-[a-z0-9]{5}$//')"; echo "pod:$pod $ip"; done >> $MAP
kubectl get svc -n $NS -o jsonpath='{range .items[*]}{.spec.clusterIP}{" "}{.metadata.name}{"\n"}{end}' | grep -v '^None' >> $MAP
kubectl get svc -n kube-system -o jsonpath='{range .items[*]}{.spec.clusterIP}{" kube-system/"}{.metadata.name}{"\n"}{end}' >> $MAP
echo "  IP 対応表 $(wc -l < $MAP) 行"

# --- 本測定 ---
read u c <<< "$(parse $POINT)"
WIN=$(( MEAS - 20 ))
for r in $(seq 1 $REPEATS); do
  label="${POINT}-r$r"; pd=$OUT/pcap/$label; mkdir -p $pd
  echo "==== $label (読み=$u 投稿=$c 回/秒) $(date -Is) ===="
  t0=$(date +%s); job "$label" $u $c $WARM $MEAS 1
  start_ms=""; for i in $(seq 1 120); do start_ms=$(kubectl logs -n $NS job/k6rho 2>/dev/null | grep -oE '@@@K6_START@@@ [0-9]+' | awk '{print $2}' | tail -1); [ -n "$start_ms" ] && break; sleep 2; done
  [ -z "$start_ms" ] && { echo "  !! k6 の開始時刻が取れない。この回は飛ばす"; kubectl delete job k6rho -n $NS --ignore-not-found >/dev/null 2>&1; continue; }
  cap_from=$(( start_ms / 1000 + WARM + 10 + 1 ))
  echo "  k6 開始 $start_ms ms → 録る区間 $cap_from から ${WIN}s"
  k6ip=$(kubectl get pods -n $NS -l app=k6rho -o jsonpath='{.items[-1].status.podIP}' 2>/dev/null); [ -n "$k6ip" ] && echo "$k6ip k6rho" >> $MAP
  while [ "$(date +%s)" -lt $cap_from ]; do sleep 0.5; done
  pids=()
  for p in "${PODS[@]}"; do
    ( kubectl exec -n $NS "$p" -c netprobe -- timeout $WIN tcpdump -i eth0 -nn -s $SNAPLEN -U -w - ip 2>/dev/null | cat > $pd/$p.pcap ) &
    pids+=($!)
  done
  wait "${pids[@]}"     # 引数なしの wait はプロセス置換 (tee) まで待つので PID を名指し (SS で踏んだ)
  cap_to=$(date +%s)
  job_wait "$label" $(( WARM + MEAS + 300 )) $t0
  python3 - "$label" "$POINT" "$start_ms" "$cap_from" "$cap_to" "$WARM" "$MEAS" "$SUM" >> "$TIMES" <<'PY'
import sys, json
lab, pt, k6s, cf, ct, warm, meas, sm = sys.argv[1:9]
d = json.loads(sm) if sm.strip() else {}
kf = int(k6s) / 1000 + int(warm); kt = kf + int(meas)
g = lambda s, k: (d.get(s) or {}).get(k, 'NA')
print(','.join(map(str, [lab, pt, round(int(k6s) / 1000, 3), cf, ct, round(kf, 3), round(kt, 3), round(int(cf) - kf, 3), round(kt - int(ct), 3),
      g('uread', 'achieved'), g('compose', 'achieved'), g('uread', 'dropped_win'), g('compose', 'dropped_win'),
      g('uread', 'failed_rate_win'), g('compose', 'failed_rate_win')])))
PY
  echo "  時刻と k6: $(tail -1 $TIMES)"
  python3 -I $E/edge_pairs_sn.py $pd $MAP "$CSV" "$label"
  kubectl get pods -n $NS --no-headers | grep -v k6rho | awk '$4!="0"{print "  !! 再起動:",$1,$4}'
  [ $r -lt $REPEATS ] && { echo "  休憩 ${REST}s"; sleep $REST; }
done
echo "DONE $(date -Is)"
