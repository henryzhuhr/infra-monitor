"""Measure early IPv4 hops via Linux ICMP datagram error queues."""
import ipaddress
import os
import select
import socket
import struct
import sys
import tempfile
import time
from pathlib import Path

RECVERR = getattr(socket, 'IP_RECVERR', 11)


def probe(target, ttl):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_ICMP) as sock:
        sock.setsockopt(socket.IPPROTO_IP, RECVERR, 1)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_TTL, ttl)
        sock.connect((target, 0))
        poll = select.poll()
        poll.register(sock, select.POLLERR)
        start = time.monotonic()
        sock.send(struct.pack('!BBHHH', 8, 0, 0, 0, ttl))
        if not poll.poll(1100):
            return None
        _, ancillary, _, _ = sock.recvmsg(256, 256, socket.MSG_ERRQUEUE)
        for level, kind, data in ancillary:
            if level == socket.IPPROTO_IP and kind == RECVERR and len(data) >= 24:
                # SO_EE_ORIGIN_ICMP, ICMP_TIME_EXCEEDED, TTL expired in transit
                if data[4:7] == bytes((2, 11, 0)):
                    return socket.inet_ntoa(data[20:24]), time.monotonic() - start


def collect(targets):
    for target in targets:
        for ttl in (2, 3):
            labels = f'target="{target}",hop="{ttl}"'
            try:
                result = probe(target, ttl)
            except OSError as exc:
                print(f'[WARNING] Probe failed at hop {ttl}: {exc}', file=sys.stderr)
                result = None
            yield f'wan_hop_reply{{{labels}}} {int(result is not None)}'
            if result:
                address, elapsed = result
                yield f'wan_hop_rtt_seconds{{{labels},address="{address}"}} {elapsed}'
    yield f'wan_hop_timestamp_seconds {time.time()}'


if __name__ == '__main__':
    targets = [str(ipaddress.IPv4Address(x)) for x in os.environ['WAN_TARGETS'].split()]
    if not 1 <= len(targets) <= 4:
        sys.exit('[ERROR] Specify 1 to 4 public IPv4 targets')
    body = '\n'.join(collect(targets)) + '\n'
    if '--check' in sys.argv:
        print(body, end='')
    else:
        directory = Path('/run/infra-monitor')
        with tempfile.NamedTemporaryFile('w', dir=directory, delete=False) as f:
            f.write(body)
        os.chmod(f.name, 0o644)
        os.replace(f.name, directory / 'wan.prom')
