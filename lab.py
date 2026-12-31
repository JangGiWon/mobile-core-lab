"""Run locally with python lab.py, or launch the two roles separately."""
import http.client
import http.server
import json
import os
from pathlib import Path
import signal
import socket
import socketserver
import struct
import subprocess
import sys
import threading
import time
import webbrowser

import diameter as d

PORT = 8080
REUSE = os.name != 'nt'  # quick restart on Unix; on Windows it lets two labs share one port


class EIR(socketserver.BaseRequestHandler):
    def handle(self):
        sock = self.request
        sock.settimeout(4)
        try:
            cer = d.receive(sock,257,True)
            d.check_app(d.fields(cer[20:]))
            ok = d.avp(268,2001)
            sock.sendall(d.packet(257,ok+d.capabilities(sock,'eir'),cer[12:20]))
            ecr = d.receive(sock,324,True)
            data = d.fields(ecr[20:])
            imei = data['Terminal-Information']['IMEI']
            status = d.DEVICES.index(imei[:14])
            body = (d.avp(263,data['Session-Id']) + ok + d.avp(277,1)
                    + d.origin('eir') + d.avp(1445,status))
            sock.sendall(d.packet(324,body,ecr[12:20]))
        except (OSError, EOFError, ValueError, KeyError, struct.error):
            return


class EIRServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = REUSE
    daemon_threads = True  # open peer connections must not delay process exit


class MME(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != '/':
            return self.send_error(404)
        self.reply('text/html',Path(__file__).with_name('index.html').read_bytes())

    def do_POST(self):
        if self.path not in ['/run/0','/run/1','/run/2'] or self.headers.get('X-Mobile-Core-Lab') != '1':
            return self.send_error(400)
        for _ in range(20):
            try:
                sock = socket.create_connection(self.server.peer,timeout=3)
                break
            except ConnectionRefusedError:
                time.sleep(.1)
            except OSError:
                return self.send_error(503)
        else:
            return self.send_error(503)
        try:
            with sock:
                trace = d.exchange(sock,int(self.path[-1]))
            self.reply('application/json',json.dumps(trace).encode())
        except (OSError, EOFError, ValueError, KeyError, struct.error):
            self.send_error(502)

    def reply(self, kind, data):
        self.send_response(200)
        self.send_header('Content-Type',kind+'; charset=utf-8')
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.end_headers()
        self.wfile.write(data)


class WebServer(http.server.ThreadingHTTPServer):
    allow_reuse_address = REUSE


def lab_running():
    c = http.client.HTTPConnection('127.0.0.1',PORT,timeout=2)
    try:
        c.request('GET','/')
        return b'<title>Mobile Core Lab' in c.getresponse().read(4096)
    except (OSError, http.client.HTTPException):
        return False
    finally:
        c.close()


def open_local():
    try:
        return WebServer(('127.0.0.1',PORT),MME)
    except OSError:
        if lab_running():
            print('Mobile Core Lab이 이미 실행 중입니다. 실행 중인 화면을 엽니다.',flush=True)
            webbrowser.open(f'http://127.0.0.1:{PORT}/')
            return None
        web = WebServer(('127.0.0.1',0),MME)
        print(f'{PORT} 포트를 사용할 수 없어 {web.server_address[1]} 포트로 시작합니다.',flush=True)
        return web


def run():
    signal.signal(signal.SIGTERM,signal.default_int_handler)  # PID 1 in a container ignores it otherwise
    sys.stdout.reconfigure(errors='replace')
    role = sys.argv[1] if len(sys.argv)>1 else 'local'
    if role in ('eir','child'):
        host = '0.0.0.0' if role=='eir' else '127.0.0.1'
        port = 3868 if role=='eir' else 0
        with EIRServer((host,port),EIR) as server:
            print(server.server_address[1],flush=True)
            if role == 'child':
                def watch_parent():
                    os.read(sys.stdin.fileno(),1)  # a buffered read would hold a lock and abort exit
                    server.shutdown()
                threading.Thread(target=watch_parent, daemon=True).start()
            server.serve_forever()
        return
    local = role=='local'
    web = open_local() if local else WebServer(('0.0.0.0',PORT),MME)
    if web is None:
        return
    with web:
        child = None
        try:
            if local:
                child = subprocess.Popen([sys.executable,__file__,'child'],stdout=subprocess.PIPE,
                                         stdin=subprocess.PIPE)
                web.peer = ('127.0.0.1',int(child.stdout.readline()))
            else:
                web.peer = ('eir',3868)
            url = f'http://127.0.0.1:{web.server_address[1]}/'
            print('EIR %s:%d' % web.peer,flush=True)
            print(url,flush=True)
            if local:
                webbrowser.open(url)
            web.serve_forever()
        finally:
            if child:
                child.terminate()
                child.wait()


if __name__ == '__main__':
    try:
        run()
    except KeyboardInterrupt:
        pass
