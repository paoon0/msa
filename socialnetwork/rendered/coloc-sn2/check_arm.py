#!/usr/bin/env python3
"""アーム切り替え・点の始めの状態確認 (2026-12-16、coloc-sn2 用。読むだけ)。run_coloc2.sh から呼ばれる。

標準入力: `kubectl get pods,endpoints,deploy,svc -n sn-test -o json`。引数: arms.json のパス、arm (sep | pA | pB | pC)、期待台数 n。
確認すること (1 つでも違えば exit 1 と理由):
  * 処理サービス 13 個のうち、吸収された Deployment は spec 0 台で Pod 0、それ以外は Pod n 台がすべて Ready
  * 同居 Pod (arms.json の pods) のコンテナ名の並びが定義どおり、それ以外の処理サービスの Pod はコンテナ 1 つ
  * 吸収された側の Service: selector が同居 Pod の Deployment を指し、Endpoints の宛先 IP = 同居 Pod の IP、宛先ポート = 定義のポート (9090 / 9091)
    それ以外の処理サービスの Service: Endpoints の宛先 IP = 自分の Pod の IP、宛先ポート 9090 (nginx は 8080)
  * 枠 (frames_ok): 全処理サービスの Deployment のコンテナの requests.cpu が arms.json の frames と一致
  * 終了処理中 (deletionTimestamp 付き) の Pod が処理サービスに無い
出力の最後の語 frames_ok=0/1。Pod が Ready = phase Running かつ condition Ready=True かつ deletionTimestamp なし。
"""
import sys, json

A = json.load(open(sys.argv[1], encoding='utf-8'))
arm, n = sys.argv[2], int(sys.argv[3])
if arm not in A['arms']:
    sys.exit('arm が不正: ' + arm)
D = A['arms'][arm]
LOGIC = A['logic']
d = json.load(sys.stdin)
pods = {s: [] for s in LOGIC}
eps, deps, svcs, term = {}, {}, {}, []
for it in d.get('items', []):
    k, md = it.get('kind'), it.get('metadata', {})
    if k == 'Pod':
        sv = (md.get('labels') or {}).get('service')
        if sv not in pods:
            continue
        if md.get('deletionTimestamp'):
            term.append(md['name'])
            continue
        st = it.get('status', {})
        ready = st.get('phase') == 'Running' and any(c.get('type') == 'Ready' and c.get('status') == 'True' for c in st.get('conditions') or [])
        pods[sv].append({'name': md['name'], 'ip': st.get('podIP'), 'ready': ready, 'conts': [c['name'] for c in it['spec']['containers']]})
    elif k == 'Endpoints':
        eps[md['name']] = ({a['ip'] for s in (it.get('subsets') or []) for a in (s.get('addresses') or [])},
                           {p['port'] for s in (it.get('subsets') or []) for p in (s.get('ports') or [])})
    elif k == 'Deployment':
        deps[md['name']] = it
    elif k == 'Service':
        svcs[md['name']] = it
bad = []
host_of = {x['guest']: (x['host'], x['port']) for x in D['localhost']}
for s in LOGIC:
    ps = pods[s]
    if s in D['absorbed']:
        if deps[s]['spec'].get('replicas') != 0 or ps:
            bad.append(f'{s} は吸収されたので 0 台のはずが spec={deps[s]["spec"].get("replicas")}, Pod {len(ps)}')
        continue
    if len(ps) != n or not all(p['ready'] for p in ps):
        bad.append(f'{s} Pod {len(ps)}台 (Ready {sum(p["ready"] for p in ps)}) 期待{n}')
    want = D['pods'].get(s, [c['name'] for c in deps[s]['spec']['template']['spec']['containers']][:1])
    if any(p['conts'] != want for p in ps):
        bad.append(f'{s} の Pod のコンテナ {sorted({tuple(p["conts"]) for p in ps})} != {want}')
for s in LOGIC:
    if s not in svcs:
        continue
    if s in host_of:
        h, port = host_of[s]
        if svcs[s]['spec'].get('selector') != {'service': h}:
            bad.append(f'Service {s} の selector {svcs[s]["spec"].get("selector")} が {h} を向いていない')
    else:
        h, port = s, (8080 if s == 'nginx-thrift' else 9090)
    ips = {p['ip'] for p in pods[h] if p['ready']}
    got_ips, got_ports = eps.get(s, (set(), set()))
    if s == 'media-frontend':
        port = None
    if got_ips != ips:
        bad.append(f'Endpoints {s} {sorted(got_ips)} != 宛先になるべき Pod ({h}) {sorted(ips)}')
    if port is not None and got_ports != {port}:
        bad.append(f'Endpoints {s} のポート {sorted(got_ports)} != {port}')
fr_bad = []
for s in LOGIC:
    if s in D['absorbed']:
        continue
    for c in deps[s]['spec']['template']['spec']['containers']:
        key = f'{c["name"]}' if s in D['pods'] else c['name']
        want = A['frames'].get(f'{s}/{key}') or A['frames'].get(f'{key}/{key}')
        got = ((c.get('resources') or {}).get('requests') or {}).get('cpu')
        if want != got:
            fr_bad.append(f'{s}/{c["name"]} {got}!={want}')
if fr_bad:
    bad.append('枠が表と違う: ' + ','.join(fr_bad))
if term:
    bad.append('終了処理中の Pod: ' + ','.join(term))
fok = 0 if fr_bad else 1
if bad:
    print('NG ' + ' / '.join(bad) + f' frames_ok={fok}')
    sys.exit(1)
print(f'OK arm={arm} n={n} pods=' + ','.join(f'{s.split("-")[0]}:{len(pods[s])}' for s in LOGIC if s not in D['absorbed']) + f' frames_ok={fok}')
