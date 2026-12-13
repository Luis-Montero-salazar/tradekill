"""Panel local de TradeKill. Solo librería estándar, solo 127.0.0.1."""
import json
import os
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import os
HOST, PORT = os.environ.get("TK_PANEL_HOST", "127.0.0.1"), 8765
HERE = Path(__file__).resolve().parent
STATE = Path("state")
EMPTY = {"empty": True, "message": "Todavía no hay datos. Inicia el bot para que empiece a escribir su estado."}
MAX_BODY = 1024


def read_json(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def write_json_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


class Handler(BaseHTTPRequestHandler):
    server_version = "TradeKillPanel"

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'")
        self.end_headers()
        self.wfile.write(body)

    def _host_ok(self):
        # Evita ataques de DNS rebinding: solo se acepta localhost
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost")

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, {"error": "host no permitido"})
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            try:
                return self._send(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
            except OSError:
                return self._send(500, {"error": "falta index.html"})
        if path == "/api/status":
            f = STATE / "status.json"
            data = read_json(f) if f.exists() else {}
            return self._send(200, data or EMPTY)
        if path == "/api/control":
            c = read_json(STATE / "control.json")
            return self._send(200, {"paused": bool(c.get("paused")), "close_all": bool(c.get("close_all")), "running": c.get("running", True) is not False})
        self._send(404, {"error": "no encontrado"})

    def do_POST(self):
        if not self._host_ok():
            return self._send(403, {"error": "host no permitido"})
        if self.headers.get("Origin") not in (None, f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"):
            return self._send(403, {"error": "origen no permitido"})
        if self.path.split("?", 1)[0] != "/api/control":
            return self._send(404, {"error": "no encontrado"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if n <= 0 or n > MAX_BODY:
            return self._send(400, {"error": "cuerpo inválido"})
        try:
            body = json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception:
            return self._send(400, {"error": "JSON inválido"})
        if not isinstance(body, dict):
            return self._send(400, {"error": "se esperaba un objeto"})
        upd = {}
        for k in ("paused", "close_all", "running"):
            if k in body:
                if not isinstance(body[k], bool):
                    return self._send(400, {"error": f"{k} debe ser verdadero o falso"})
                upd[k] = body[k]
        if not upd:
            return self._send(400, {"error": "nada que actualizar"})
        f = STATE / "control.json"
        cur = read_json(f)
        cur.update(upd)
        cur = {"paused": bool(cur.get("paused")), "close_all": bool(cur.get("close_all")), "running": cur.get("running", True) is not False}
        try:
            write_json_atomic(f, cur)
        except OSError:
            return self._send(500, {"error": "no se pudo escribir control.json"})
        self._send(200, cur)

    def log_message(self, fmt, *args):
        pass


def main():
    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Panel de TradeKill en http://127.0.0.1:{PORT}  (Ctrl+C para cerrar)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
