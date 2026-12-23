#!/usr/bin/env python3
"""アーム切り替え・点の始めの状態確認 (2026-12-14、3 アーム版)。run_coloc.sh から呼ばれる。実験は動かさず、読むだけ。

標準入力: `kubectl get pods,endpoints,deploy -n sn-test -o json`。引数: arm (sep | coloc-compose | coloc-htl) と 期待台数 n。
確認すること (1 つでも違えば exit 1 と理由を出す):
  nginx-thrift の Pod が n 台 (Ready)。コンテナ数は sep 1 つ、同居アームは 2 つ (nginx + 相手)
  compose-post-service : sep・coloc-htl は Pod n 台 (コンテナ 1 つ)、coloc-compose は Deployment が spec 0 台で Pod 0
  home-timeline-service: sep・coloc-compose は Pod n 台 (コンテナ 1 つ)、coloc-htl は Deployment が spec 0 台で Pod 0
  終了処理中 (deletionTimestamp 付き) の Pod が 3 つの Deployment に無い
  Endpoints compose-post-service / home-timeline-service の宛先 IP の集合 = 「宛先になるべき Pod」の IP の集合
     (同居した相手なら nginx-thrift の Pod、単独なら自分の Pod)。Endpoints nginx-thrift の宛先 = nginx-thrift の Pod
Pod が Ready = phase Running かつ condition Ready=True かつ deletionTimestamp なし。
"""
import sys, json

arm, n = sys.argv[1], int(sys.argv[2])
SV = ('nginx-thrift', 'compose-post-service', 'home-timeline-service')
d = json.load(sys.stdin)
pods, eps, deps = {s: [] for s in SV}, {}, {}
terminating = []
for it in d.get('items', []):
    k, md = it.get('kind'), it.get('metadata', {})
    if k == 'Pod':
        sv = (md.get('labels') or {}).get('service')
        if sv not in SV:
            continue
        if md.get('deletionTimestamp'):
            terminating.append(md['name'])
            continue
        st = it.get('status', {})
        ready = st.get('phase') == 'Running' and any(c.get('type') == 'Ready' and c.get('status') == 'True' for c in st.get('conditions') or [])
        pods[sv].append({'name': md['name'], 'ip': st.get('podIP'), 'ready': ready, 'nc': len(it['spec']['containers'])})
    elif k == 'Endpoints':
        eps[md['name']] = {a['ip'] for s in (it.get('subsets') or []) for a in (s.get('addresses') or [])}
    elif k == 'Deployment':
        deps[md['name']] = it.get('spec', {}).get('replicas')
if arm not in ('sep', 'coloc-compose', 'coloc-htl'):
    sys.exit('arm が不正: ' + arm)
host = {'compose-post-service': 'coloc-compose', 'home-timeline-service': 'coloc-htl'}   # そのサービスが nginx と同居するアーム
bad = []
nx = pods['nginx-thrift']
if len(nx) != n or not all(p['ready'] for p in nx):
    bad.append(f'nginx-thrift Pod {len(nx)}台 (Ready {sum(p["ready"] for p in nx)}) 期待{n}')
want_nc = 1 if arm == 'sep' else 2
if any(p['nc'] != want_nc for p in nx):
    bad.append(f'nginx-thrift の Pod のコンテナ数が {want_nc} でない')
nxips = {p['ip'] for p in nx if p['ready']}
for s, ar in host.items():
    ps = pods[s]
    if arm == ar:
        if deps.get(s) != 0 or ps:
            bad.append(f'{s} は同居中なので Deployment 0 台のはずが spec={deps.get(s)}, Pod {len(ps)}')
        target = nxips
    else:
        if len(ps) != n or not all(p['ready'] for p in ps):
            bad.append(f'{s} Pod {len(ps)}台 (Ready {sum(p["ready"] for p in ps)}) 期待{n}')
        if any(p['nc'] != 1 for p in ps):
            bad.append(f'{s} の Pod のコンテナ数が 1 でない')
        target = {p['ip'] for p in ps if p['ready']}
    if eps.get(s) != target:
        bad.append(f'Endpoints {s} {sorted(eps.get(s) or [])} != 宛先になるべき Pod {sorted(target)}')
if eps.get('nginx-thrift') != nxips:
    bad.append(f'Endpoints nginx-thrift {sorted(eps.get("nginx-thrift") or [])} != nginx Pod {sorted(nxips)}')
if terminating:
    bad.append('終了処理中の Pod: ' + ','.join(terminating))
if bad:
    print('NG ' + ' / '.join(bad))
    sys.exit(1)
print(f'OK arm={arm} n={n} nginx={len(nx)} compose_pods={len(pods["compose-post-service"])} htl_pods={len(pods["home-timeline-service"])}')
