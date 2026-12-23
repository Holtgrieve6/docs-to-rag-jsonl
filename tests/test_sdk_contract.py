"""Exercise the real installed SDK against a fictional local HTTP response."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import unittest

from collect import collect
from dataset import build
try:
    from nstdata_ai_crawl import NstDataClient
except ImportError:
    NstDataClient = None


@unittest.skipUnless(NstDataClient, 'Install requirements.txt for SDK HTTP contract check')
class SDKContractTests(unittest.TestCase):
    def test_referenced_markdown_and_request_contract(self):
        requests = []
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                requests.append((self.path, body, self.headers.get('x-api-key')))
                raw = {'code':200,'err':False,'data':{'status':'completed','success':True,'id':'fictional',
                    'data':{'markdownRef':'fictional-markdown', 'truncated':False, 'metadata':{'statusCode':200}}}}
                payload = json.dumps(raw).encode()
                self.send_response(200); self.end_headers(); self.wfile.write(payload)

            def do_GET(self):
                requests.append((self.path, None, self.headers.get('x-api-key')))
                self.send_response(200); self.end_headers(); self.wfile.write(b'# Local fixture\n\nNo cloud request occurred.\n')

        with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
            try:
                with tempfile.TemporaryDirectory() as directory:
                    out = Path(directory)
                    with NstDataClient('fictional-test-token', base_url=f'http://127.0.0.1:{server.server_port}') as client:
                        rows = collect(['https://example.test/docs'], out/'capture', client)
                    result = build(out/'capture/pages.json', out/'dataset')
                    self.assertEqual(result['unique_chunks'], 1)
                    self.assertEqual(rows[0]['task_id'], 'fictional')
                    self.assertEqual(requests[0][0], '/api/v1/crawl/scrape')
                    self.assertEqual(requests[0][1]['formats'], ['markdown'])
                    self.assertTrue(requests[0][1]['onlyMainContent'])
                    self.assertIn('st=fictional-markdown', requests[1][0])
                    self.assertTrue(all(r[2] == 'fictional-test-token' for r in requests))
            finally:
                server.shutdown(); thread.join()


if __name__ == '__main__':
    unittest.main()
