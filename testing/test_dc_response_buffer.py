"""Real isolated Chromium body retention; no external network or user browser."""
import json
import unittest
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from playwright.sync_api import sync_playwright, Error


class ResponseBuffer(unittest.TestCase):
    def test_cache_eviction_and_explicit_retention_for_the_same_public_payload(self):
        fixture=json.loads((Path(__file__).parent/'fixtures/dc-boss-discovery-source.json').read_text(encoding='utf-8'))
        body=fixture['search']
        body['data']['businessResults']=[{'local_model_padding':'x'*(12*1024*1024)}]
        payload=json.dumps(body,separators=(',',':'))
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_GET(self):
                self.send_response(200);self.send_header('Content-Type','text/html');self.end_headers()
                self.wfile.write(b'<main>LOCAL SOURCE MODEL</main>')
            def do_POST(self):
                self.rfile.read(int(self.headers.get('Content-Length','0')))
                data=payload.encode('utf-8')
                self.send_response(200);self.send_header('Content-Type','application/json')
                self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(data)));self.end_headers()
                self.wfile.write(data)
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        thread=Thread(target=server.serve_forever,daemon=True);thread.start()
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        origin='http://127.0.0.1:'+str(server.server_port)
        api=origin+'/public-source'
        proof=[]
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True)
            for configured in [False,True]:
                context=browser.new_context()
                context.route('**/*',lambda route:route.continue_() if route.request.url.startswith(origin+'/') else route.abort())
                page=context.new_page();page.goto(origin+'/business/business-license-search')
                session=context.new_cdp_session(page);ids=[]
                session.on('Network.responseReceived',lambda event:ids.append(event['requestId']) if event['response']['url']==api else None)
                session.send('Network.enable',{'maxTotalBufferSize':96*1024*1024,'maxResourceBufferSize':64*1024*1024} if configured else
                    {'maxTotalBufferSize':1024*1024,'maxResourceBufferSize':1024*1024})
                size=page.evaluate('''api => new Promise((resolve,reject)=>{
                    const xhr=new XMLHttpRequest();xhr.open('POST',api);
                    xhr.onload=()=>resolve(xhr.responseText.length);xhr.onerror=()=>reject(Error('Local response failed'));
                    xhr.send('{}');})''',api)
                self.assertEqual(size,len(payload));self.assertEqual(len(ids),1)
                if configured:
                    retained=session.send('Network.getResponseBody',{'requestId':ids[0]})
                    self.assertEqual(json.loads(retained['body'])['data']['licensingResults'],body['data']['licensingResults'])
                    self.assertEqual(len(retained['body']),len(payload))
                else:
                    with self.assertRaisesRegex(Error,'evicted from inspector cache'):
                        session.send('Network.getResponseBody',{'requestId':ids[0]})
                proof.append({'configured':configured,'characters':size,'requests':len(ids)})
                context.close()
            browser.close()
        print('Native Chromium response retention proof:',json.dumps(proof))


if __name__=='__main__':unittest.main()
