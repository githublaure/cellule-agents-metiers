"""Un seul POST de Pi vers une instance Ollama privée. Aucune redirection HTTP."""
import http.client
import json
import secrets
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODELE = "qwen3:8b"


def local(port, route):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
    try:
        c.request("GET", route)
        r = c.getresponse()
        if r.status != 200:
            raise OSError("Ollama indisponible")
        return json.load(r)
    finally:
        c.close()


@contextmanager
def passage(port, schema, reserver):
    """Le quota est débité au transfert réel, même si Pi abandonne ensuite."""
    secret = secrets.token_hex(24)
    unique = threading.Lock()

    class Passage(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            if (self.path != "/v1/chat/completions" or
                    self.headers.get("Authorization") != "Bearer " + secret):
                return self.send_error(403)
            n = int(self.headers.get("Content-Length", "0"))
            if not 0 < n <= 524288:
                return self.send_error(413)
            d = json.loads(self.rfile.read(n))
            if d.get("model") != MODELE or not unique.acquire(False):
                return self.send_error(400)
            if not reserver():
                return self.send_error(409)
            body = dict(model=MODELE, messages=d["messages"], stream=bool(d.get("stream")),
                        temperature=0, max_tokens=4096, reasoning_effort="none",
                        response_format={"type": "json_schema", "json_schema":
                                         {"name": "resultat", "schema": schema}})
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=120)
            try:
                c.request("POST", self.path, json.dumps(body), {"Content-Type": "application/json"})
                r = c.getresponse()
                self.send_response(200 if r.status == 200 else 502)
                self.send_header("Content-Type", r.getheader("Content-Type", "application/json"))
                self.end_headers()
                while True:
                    bloc = r.read1(8192)
                    if not bloc:
                        break
                    self.wfile.write(bloc)
            except OSError:
                self.close_connection = True
            finally:
                c.close()

    with ThreadingHTTPServer(("127.0.0.1", 0), Passage) as srv:
        threading.Thread(target=srv.serve_forever, args=(.1,), daemon=True).start()
        try:
            yield {"providers": {"ollama": {
                "api": "openai-completions", "apiKey": secret,
                "baseUrl": f"http://127.0.0.1:{srv.server_port}/v1",
                "models": [{"id": MODELE, "reasoning": False, "contextWindow": 32768, "maxTokens": 4096}]
            }}}
        finally:
            srv.shutdown()
