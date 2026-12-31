"""Mobile Core Lab's small Diameter wire subset for two controlled lab peers."""
import secrets
import socket
import struct

S13 = 16777252
REALM = 'mobilecore.test'
DEVICES = ['00101000000001', '00101000000002', '00101000000003']
NAMES = {257:'Host-IP-Address', 258:'Auth-Application-Id', 260:'Vendor-Specific-Application-Id',
         263:'Session-Id', 264:'Origin-Host', 266:'Vendor-Id', 268:'Result-Code',
         269:'Product-Name', 277:'Auth-Session-State', 283:'Destination-Realm',
         296:'Origin-Realm', 1401:'Terminal-Information', 1402:'IMEI', 1445:'Equipment-Status'}


def avp(code, value):
    if isinstance(value, int):
        value = struct.pack('!I', value)
    elif isinstance(value, str):
        value = value.encode()
    vendor = struct.pack('!I', 10415) if code >= 1400 else b''
    flags = (128 if vendor else 0) | (0 if code == 269 else 64)
    n = 8 + len(vendor) + len(value)
    return struct.pack('!II', code, flags << 24 | n) + vendor + value + bytes(-n % 4)


def fields(data, depth=0):
    if depth > 3:
        raise ValueError('nesting')
    out = {}
    while data:
        code, bits = struct.unpack('!II', data[:8])
        size = bits & 0xffffff
        start = 12 if bits >> 31 else 8
        padded = (size + 3) & ~3
        if not start <= size <= padded <= len(data):
            raise ValueError('AVP size')
        v = data[start:size]
        data = data[padded:]
        if code in (260, 1401):
            v = fields(v, depth+1)
        elif code == 257:
            v = socket.inet_ntoa(v[2:])
        elif code in (258,266,268,277,1445):
            v, = struct.unpack('!I', v)
        else:
            v = v.decode()
        out[NAMES[code]] = v
    return out


def packet(cmd, body, ids=None):
    flags = (128 if ids is None else 0) | (64 if cmd == 324 else 0)
    app = S13 if cmd == 324 else 0
    return struct.pack('!III', 1 << 24 | (20+len(body)), flags << 24 | cmd, app) + (
        secrets.token_bytes(8) if ids is None else ids) + body


def receive(sock, cmd, request):
    head = sock.recv(4)
    if not head:
        raise EOFError
    buf = bytearray(head)
    target = 4
    while True:
        while len(buf) < target:
            part = sock.recv(target-len(buf))
            if not part:
                raise EOFError
            buf.extend(part)
        if target != 4:
            break
        target = int.from_bytes(buf[1:], 'big')
        if buf[0] != 1 or not 20 <= target <= 65536:
            raise ValueError('header')
    expected = packet(cmd, b'', None if request else bytes(8))
    if buf[4:12] != expected[4:12]:
        raise ValueError('unexpected command')
    return bytes(buf)


def origin(peer):
    return avp(264, peer+'.'+REALM) + avp(296, REALM)


def capabilities(sock, peer):
    address = b'\x00\x01' + socket.inet_aton(sock.getsockname()[0])
    return (origin(peer) + avp(257,address) + avp(266,0) + avp(269,'Mobile Core Lab')
            + avp(260,avp(266,10415)+avp(258,S13)))


def check_app(attrs):
    if attrs['Vendor-Specific-Application-Id'] != {'Vendor-Id':10415,'Auth-Application-Id':S13}:
        raise ValueError('S13 unavailable')


def exchange(sock, device):
    trace = []

    def ask(cmd, body, label):
        req = packet(cmd, body)
        sock.sendall(req)
        ans = receive(sock,cmd,False)
        for raw, suffix in [(req,'R'),(ans,'A')]:
            trace.append(dict(name=label+suffix, command=cmd, app=int.from_bytes(raw[8:12],'big'),
                              hop=raw[12:16].hex(), end=raw[16:20].hex(),
                              avps=fields(raw[20:]), hex=raw.hex(' ')))
        if req[12:20] != ans[12:20] or trace[-1]['avps']['Result-Code'] != 2001:
            raise ValueError('mismatched or unsuccessful answer')
        return trace[-1]['avps']

    check_app(ask(257,capabilities(sock,'mme'),'CE'))
    sid = 'mme.'+REALM+';'+str(secrets.randbits(32))+';'+str(secrets.randbits(32))
    result = ask(324, avp(263,sid)+avp(277,1)+origin('mme')+avp(283,REALM)
                 +avp(1401,avp(1402,DEVICES[device])), 'EC')
    if result['Session-Id'] != sid:
        raise ValueError('session')
    return trace
