import http.client
import json
import os
import re
import socket
import socketserver
import subprocess
import sys
import threading
import time
import unittest
from contextlib import ExitStack
from pathlib import Path
import diameter as d
import lab

STATUS_BY_DEVICE = [0,1,2]
LAUNCH = "import webbrowser, lab; webbrowser.open = lambda url: print('opened',url,flush=True); lab.PORT = {}; lab.run()"


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1',0))
        return s.getsockname()[1]


def query(address, device):
    c = http.client.HTTPConnection(*address,timeout=5)
    try:
        c.request('POST',f'/run/{device}',headers={'X-Mobile-Core-Lab':'1'})
        res = c.getresponse()
        return res.status, res.read()
    finally:
        c.close()


def within(seconds, action):
    result = []
    worker = threading.Thread(target=lambda: result.append(action()),daemon=True)
    worker.start()
    worker.join(seconds)
    if not result:
        raise AssertionError(f'not finished within {seconds}s')
    return result[0]


def rebind(address):
    with socket.socket() as s:
        if os.name != 'nt':
            s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)  # allow TIME_WAIT, not a listener
        s.bind(address)


class LabTest(unittest.TestCase):
    def test_browser_to_eir(self):
        with ExitStack() as stack:
            def serve(cls, handler):
                server = stack.enter_context(cls(('127.0.0.1',0),handler))
                threading.Thread(target=server.serve_forever,args=(.02,),daemon=True).start()
                stack.callback(server.shutdown)
                return server
            eir = serve(lab.EIRServer,lab.EIR)
            web = serve(lab.http.server.ThreadingHTTPServer,lab.MME)
            web.peer = eir.server_address
            c = http.client.HTTPConnection(*web.server_address,timeout=5)
            c.request('GET','/')
            self.assertIn(b'Mobile Core Lab',c.getresponse().read())
            for i in range(3):
                c.request('POST',f'/run/{i}',headers={'X-Mobile-Core-Lab':'1'})
                t = json.load(c.getresponse())
                self.assertEqual([x['name'] for x in t], ['CER','CEA','ECR','ECA'])
                self.assertEqual(t[3]['avps']['Equipment-Status'],i)
                self.assertEqual(t[3]['avps']['Result-Code'],2001)
                self.assertEqual(t[2]['hop'],t[3]['hop'])
                self.assertEqual(bytes.fromhex(t[2]['hex'])[4:12].hex(),'c000014401000024')
            c.close()


class Chunks:
    """A socket whose recv never returns more than size bytes."""
    def __init__(self, data, size):
        self.data, self.size = data, size

    def recv(self, n):
        n = min(n,self.size)
        part, self.data = self.data[:n], self.data[n:]
        return part


class ReceiveTest(unittest.TestCase):
    good = d.packet(257,d.origin('mme'))

    def test_reassembles_any_split(self):
        for size in (1,3,7,len(self.good)):
            with self.subTest(size=size):
                self.assertEqual(d.receive(Chunks(self.good+b'next',size),257,True),self.good)

    def test_rejects_bad_header_and_early_end(self):
        for header in (b'\x02'+self.good[1:4],b'\x01'+(19).to_bytes(3,'big'),b'\x01'+(65537).to_bytes(3,'big')):
            with self.subTest(header.hex()), self.assertRaisesRegex(ValueError,'header'):
                d.receive(Chunks(header+self.good[4:]+bytes(65537),65537),257,True)
        for end in (0,2,4,30):
            with self.subTest(end=end), self.assertRaises(EOFError):
                d.receive(Chunks(self.good[:end],65536),257,True)


class TransportTest(unittest.TestCase):
    def serve(self, cls, handler):
        server = cls(('127.0.0.1',0),handler)
        threading.Thread(target=server.serve_forever,args=(.02,),daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def connect(self, server):
        s = socket.create_connection(server.server_address,timeout=6)
        self.addCleanup(s.close)
        return s

    def assert_closed(self, sock, seconds):
        begin = time.monotonic()
        try:
            self.assertEqual(sock.recv(1),b'')
        except ConnectionError:
            pass
        self.assertLess(time.monotonic()-begin,seconds)

    def test_eir_accepts_fragmented_messages(self):
        s = self.connect(self.serve(lab.EIRServer,lab.EIR))
        s.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)

        def send(message):
            for a, b in [(0,2),(2,4),(4,20),(20,31),(31,len(message))]:
                s.sendall(message[a:b])
                time.sleep(.02)
        send(d.packet(257,d.capabilities(s,'mme')))
        d.receive(s,257,False)
        send(d.packet(324,d.avp(263,'mme;1;1')+d.avp(277,1)+d.origin('mme')+d.avp(283,d.REALM)
                      +d.avp(1401,d.avp(1402,d.DEVICES[1]))))
        answer = d.fields(d.receive(s,324,False)[20:])
        self.assertEqual((answer['Result-Code'],answer['Equipment-Status']),(2001,1))

    def test_eir_rejects_bad_lengths_and_keeps_serving(self):
        server = self.serve(lab.EIRServer,lab.EIR)
        good = ReceiveTest.good
        bad = {'version':b'\x02'+good[1:], 'below header':good[:1]+(19).to_bytes(3,'big')+good[4:],
               'over limit':good[:1]+(65537).to_bytes(3,'big')+good[4:],
               'AVP beyond message':d.packet(257,(264).to_bytes(4,'big')+b'\x40\x00\x00\xff'),
               'AVP below header':d.packet(257,(264).to_bytes(4,'big')+b'\x40\x00\x00\x07')}
        for name, message in bad.items():
            with self.subTest(name):
                s = self.connect(server)
                s.sendall(message)
                self.assert_closed(s,2)
        s = self.connect(server)
        s.sendall(good[:30])
        s.shutdown(socket.SHUT_WR)
        self.assert_closed(s,2)
        s = self.connect(server)
        self.assertEqual(d.exchange(s,0)[3]['avps']['Equipment-Status'],0)

    def test_broken_or_silent_peer_does_not_hang(self):
        release = threading.Event()
        self.addCleanup(release.set)

        def peer(prefix, stall):
            class Peer(socketserver.BaseRequestHandler):
                def handle(self):
                    d.receive(self.request,257,True)
                    self.request.sendall(prefix)
                    if stall:
                        release.wait(10)
            web = self.serve(lab.http.server.ThreadingHTTPServer,lab.MME)
            web.peer = self.serve(lab.EIRServer,Peer).server_address
            return web.server_address
        half = d.packet(257,d.origin('eir'),bytes(8))[:30]
        self.assertEqual(query(peer(half,False),0)[0],502)
        self.assertEqual(query(peer(b'\x01\x00\x00\x13',False),0)[0],502)
        silent = self.connect(self.serve(lab.EIRServer,lab.EIR))
        silent.sendall(b'\x01\x00')
        begin = time.monotonic()
        self.assertEqual(query(peer(half,True),0)[0],502)
        self.assert_closed(silent,5)
        self.assertLess(time.monotonic()-begin,5)


class ProcessTest(unittest.TestCase):
    def start(self, port):
        p = subprocess.Popen([sys.executable,'-B','-c',LAUNCH.format(port)],cwd=Path(lab.__file__).parent,
                             stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        self.addCleanup(p.stdout.close)
        self.addCleanup(p.stderr.close)
        self.addCleanup(p.wait,5)
        self.addCleanup(p.kill)
        return p

    def addresses(self, p):
        def read():
            text = b''
            while b'http://' not in text:
                line = p.stdout.readline()
                if not line:
                    raise AssertionError('lab exited early')
                text += line
            return text
        return [('127.0.0.1',int(n)) for n in re.findall(rb'127\.0\.0\.1:(\d+)',within(10,read))]

    def assert_all_exit(self, p, seconds):
        # Both processes hold this pipe, so end of file means the child has exited too.
        errors = within(seconds,p.stderr.read)
        self.assertNotIn(b'Fatal Python error',errors)
        p.wait(1)

    def test_child_exits_with_parent(self):
        for stop in (subprocess.Popen.kill,subprocess.Popen.terminate):  # the same call on Windows
            with self.subTest(stop.__name__):
                self.check_exit(stop)

    def test_second_start_opens_running_lab(self):
        port = free_port()
        self.addresses(self.start(port))
        second = self.start(port)
        out = within(10,second.stdout.read)
        self.assertIn(f'opened http://127.0.0.1:{port}/'.encode(),out)
        self.assertNotIn(b'EIR',out)
        self.assertEqual(second.wait(5),0)

    def test_port_used_by_another_program(self):
        with socket.create_server(('127.0.0.1',0)) as other:
            port = other.getsockname()[1]
            eir, web = self.addresses(self.start(port))
            self.assertNotEqual(web[1],port)
            self.assertEqual(query(web,0)[0],200)

    def check_exit(self, stop):
        p = self.start(free_port())
        eir, web = self.addresses(p)
        for device, status in enumerate(STATUS_BY_DEVICE):
            code, body = query(web,device)
            self.assertEqual(code,200)
            self.assertEqual(json.loads(body)[3]['avps']['Equipment-Status'],status)
        with socket.create_connection(eir,timeout=2) as idle:
            idle.sendall(d.packet(257,d.capabilities(idle,'mme')))
            d.receive(idle,257,False)  # the EIR now waits for an ECR on this connection
            stop(p)
            self.assert_all_exit(p,2)
        rebind(eir)
        rebind(web)


if __name__ == '__main__':
    unittest.main()
