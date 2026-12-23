#!/usr/bin/env python3
# post-storage-memcached の stats を 1 行の CSV で出す (port-forward 11211 経由)。
# 使い方: python3 memstats.py <label>  → label,time,curr_items,bytes_MB,limit_maxbytes_MB,get_hits,get_misses,evictions
import socket, sys, datetime
s = socket.create_connection(('127.0.0.1', 11211), timeout=5); s.sendall(b'stats\r\n'); buf = b''
while not buf.endswith(b'END\r\n'):
    buf += s.recv(65536)
st = dict(l.split()[1:3] for l in buf.decode().splitlines() if l.startswith('STAT'))
mb = lambda k: '%.1f' % (int(st[k]) / 2**20)
print(','.join([sys.argv[1], datetime.datetime.now().astimezone().isoformat(timespec='seconds'), st['curr_items'], mb('bytes'), mb('limit_maxbytes'), st['get_hits'], st['get_misses'], st['evictions']]))
