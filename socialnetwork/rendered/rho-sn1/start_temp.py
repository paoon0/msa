import csv, json, subprocess, sys, urllib.parse
PROM='http://prometheus-grafana-kube-pr-prometheus.monitoring.svc:9090/api/v1/query'
def q(expr,t):
    u=PROM+'?'+urllib.parse.urlencode({'query':expr,'time':f'{t:.3f}'})
    o=subprocess.run(['kubectl','exec','promq','-n','sn-tools','--','curl','-s','--max-time','40',u],capture_output=True,text=True).stdout
    r=json.loads(o)['data']['result']
    return float(r[0]['value'][1]) if r else None
rows=list(csv.DictReader(open(sys.argv[1],encoding='utf-8-sig')))
out=[]
for r in rows:
    t=float(r['k6_start'])
    a=q('max(max_over_time(node_hwmon_temp_celsius{chip=~".*coretemp.*"}[30s]))',t)
    b=q('max(max_over_time(node_hwmon_temp_celsius[30s]))',t)
    out.append((r['cycle'],r['replicas'],r['point'],a,b))
    print(*out[-1],sep=',',flush=True)
