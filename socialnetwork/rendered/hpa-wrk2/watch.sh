#!/bin/bash
# 15 秒ごとに HPA の現在利用率・台数を CSV へ (time,hpa,cpu_now%,target%,replicas)。DUR 秒で終了
OUT=$1; DUR=${2:-1100}
echo "time,hpa,cpu_now,target,replicas" > "$OUT"
end=$((SECONDS+DUR))
while [ $SECONDS -lt $end ]; do
  t=$(date +%H:%M:%S)
  kubectl get hpa -n sn-test -o jsonpath='{range .items[*]}{.metadata.name},{.status.currentMetrics[0].resource.current.averageUtilization},{.spec.metrics[0].resource.target.averageUtilization},{.status.currentReplicas}{"\n"}{end}' | sed "s/^/$t,/" >> "$OUT"
  sleep 15
done
