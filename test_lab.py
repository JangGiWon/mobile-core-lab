import http.client
import json
import threading
import unittest
from contextlib import ExitStack
import lab


class LabTest(unittest.TestCase):
    def test_browser_to_eir(self):
        with ExitStack() as stack:
            def serve(cls, handler):
                server = stack.enter_context(cls(('127.0.0.1',0),handler))
                threading.Thread(target=server.serve_forever,daemon=True).start()
                stack.callback(server.shutdown)
                return server
            eir = serve(lab.socketserver.ThreadingTCPServer,lab.EIR)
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
