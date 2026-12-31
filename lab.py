"""Run locally with python lab.py, or launch the two roles separately."""
import http.server
import json
from pathlib import Path
import socket
import socketserver
import struct
import subprocess
import sys
import threading
import time
import webbrowser

import diameter as d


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


def run():
    role = sys.argv[1] if len(sys.argv)>1 else 'local'
    if role in ('eir','child'):
        host = '0.0.0.0' if role=='eir' else '127.0.0.1'
        port = 3868 if role=='eir' else 0
        with socketserver.ThreadingTCPServer((host,port),EIR) as server:
            print(server.server_address[1],flush=True)
            if role == 'child':
                def watch_parent():
                    sys.stdin.buffer.read(1)
                    server.shutdown()
                threading.Thread(target=watch_parent, daemon=True).start()
            server.serve_forever()
        return
    local = role=='local'
    with http.server.ThreadingHTTPServer(('127.0.0.1' if local else '0.0.0.0', 8080),MME) as web:
        child = None
        try:
            if local:
                child = subprocess.Popen([sys.executable,__file__,'child'],stdout=subprocess.PIPE,
                                         stdin=subprocess.PIPE)
                web.peer = ('127.0.0.1',int(child.stdout.readline()))
            else:
                web.peer = ('eir',3868)
            url = 'http://127.0.0.1:8080/'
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
