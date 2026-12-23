#!/usr/bin/env python3
"""DeathStarBench socialNetwork/scripts/init_social_graph.py と同じ登録・フォローを、標準ライブラリだけで送る。
使い方: python3 sn_init_graph.py <socialNetwork ディレクトリ> <http://host:port> [graph] [並列数]
公式との違い: aiohttp の代わりに urllib + スレッド。payload・順序 (登録 → フォロー、各エッジ双方向) は公式と同じ。投稿 (--compose) はしない。
"""
import sys, os, urllib.request, urllib.parse, collections
from concurrent.futures import ThreadPoolExecutor

root, addr = sys.argv[1], sys.argv[2].rstrip('/')
graph = sys.argv[3] if len(sys.argv) > 3 else 'socfb-Reed98'
par = int(sys.argv[4]) if len(sys.argv) > 4 else 20
base = os.path.join(root, 'datasets/social-graph', graph, graph)

# 公式 getNumNodes / getEdges と同じ読み方
nodes = int(open(base + '.nodes').readline()) if os.path.getsize(base + '.nodes') else None
edges = [l.strip().split() for l in open(base + '.edges') if l.strip()]
if nodes is None:  # .nodes が空のときは edges の最大 ID + 1
    nodes = max(int(x) for e in edges for x in e) + 1


def post(path, data):
    req = urllib.request.Request(addr + path, data=urllib.parse.urlencode(data).encode())
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return 'ERR'


def run(name, jobs):
    c = collections.Counter()
    with ThreadPoolExecutor(par) as ex:
        for s in ex.map(lambda a: post(*a), jobs):
            c[s] += 1
    print(f'{name}: {dict(c)}', flush=True)


run('register', [('/wrk2-api/user/register',
                  {'first_name': f'first_name_{u}', 'last_name': f'last_name_{u}', 'username': f'username_{u}',
                   'password': f'password_{u}', 'user_id': str(u)}) for u in range(nodes)])
jobs = []
for a, b in edges:
    jobs.append(('/wrk2-api/user/follow', {'user_name': f'username_{a}', 'followee_name': f'username_{b}'}))
    jobs.append(('/wrk2-api/user/follow', {'user_name': f'username_{b}', 'followee_name': f'username_{a}'}))
run('follow', jobs)
