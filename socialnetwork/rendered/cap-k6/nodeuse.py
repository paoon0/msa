#!/usr/bin/env python3
"""段の終わりの時刻 (引数) から、直前 2 分のノード CPU (使用コア・16 コア比 %)、メモリ使用率 % (1 - MemAvailable/MemTotal)、
sn-test でいちばん CPU を使ったコンテナとその CPU・絞り % を Prometheus (localhost:9091) から出して、CSV の 6 列で返す。"""
import sys, json, datetime, urllib.request, urllib.parse
t = datetime.datetime.fromisoformat(sys.argv[1]).timestamp() - 5
def q(e):
    r = json.load(urllib.request.urlopen('http://localhost:9091/api/v1/query?' + urllib.parse.urlencode({'query': e, 'time': t})))['data']['result']
    return r
ncpu = float(q('count(count by (cpu)(node_cpu_seconds_total))')[0]['value'][1])
busy = float(q('sum(rate(node_cpu_seconds_total{mode!="idle",mode!="iowait"}[2m]))')[0]['value'][1])
mem = 100 * (1 - float(q('node_memory_MemAvailable_bytes')[0]['value'][1]) / float(q('node_memory_MemTotal_bytes')[0]['value'][1]))
c = q('sum by (container)(rate(container_cpu_usage_seconds_total{namespace="sn-test",container!="",container!="POD"}[2m]))')
top = max(c, key=lambda x: float(x['value'][1])); name = top['metric']['container']
th = q(f'sum(rate(container_cpu_cfs_throttled_periods_total{{namespace="sn-test",container="{name}"}}[2m]))/sum(rate(container_cpu_cfs_periods_total{{namespace="sn-test",container="{name}"}}[2m]))')
thp = 100 * float(th[0]['value'][1]) if th else 0
print(f'{busy:.2f},{100*busy/ncpu:.1f},{mem:.1f},{name},{1000*float(top["value"][1]):.0f},{thp:.0f}')
