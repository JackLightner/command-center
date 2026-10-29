"""A tiny Chrome DevTools Protocol client for tests (stdlib only): drives a real headless Edge or Chrome with real mouse and key events and sees real
new tabs, which a --dump-dom run can not (no clicks with a user gesture, no popups). Used by test_snapshot_links.py."""
import base64, hashlib, json, os, socket, struct, subprocess, tempfile, time, urllib.request
from urllib.parse import urlparse

import pdfexport  # noqa: E402  (find_browser: Edge, else Chrome)

BROWSER = pdfexport.find_browser()


class WS:
    def __init__(self, url):
        u = urlparse(url)
        self.s = socket.create_connection((u.hostname, u.port), timeout=60)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall(("GET %s HTTP/1.1\r\nHost: %s:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n" % (u.path, u.hostname, u.port, key)).encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.s.recv(4096)
        self.rest = buf.split(b"\r\n\r\n", 1)[1]
        self.id = 0

    def _read(self, n):
        while len(self.rest) < n:
            self.rest += self.s.recv(65536)
        out, self.rest = self.rest[:n], self.rest[n:]
        return out

    def send(self, obj):
        data = json.dumps(obj).encode()
        hdr = bytes([0x81])
        n = len(data)
        hdr += bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + struct.pack(">H", n) if n < 65536 else bytes([0x80 | 127]) + struct.pack(">Q", n)
        mask = os.urandom(4)
        self.s.sendall(hdr + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def recv(self):
        msg = b""
        while True:
            b0, b1 = self._read(2)
            n = b1 & 0x7f
            if n == 126:
                n = struct.unpack(">H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._read(8))[0]
            msg += self._read(n)
            if b0 & 0x80:
                return json.loads(msg.decode("utf-8", "replace"))

    def call(self, method, **params):
        self.id += 1
        i = self.id
        self.send({"id": i, "method": method, "params": params})
        while True:
            m = self.recv()
            if m.get("id") == i:
                if "error" in m:
                    raise RuntimeError(m["error"])
                return m.get("result", {})


class Edge:
    def __init__(self, port=None):
        if port is None:
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                port = s.getsockname()[1]
        self.port = port
        self.proc = subprocess.Popen([BROWSER, "--headless=new", "--disable-gpu", "--no-first-run", "--mute-audio", "--window-size=1440,1000",
                                      "--remote-debugging-port=%d" % port, "--user-data-dir=" + tempfile.mkdtemp(prefix="cdp-"), "about:blank"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                self.targets()
                break
            except Exception:
                time.sleep(0.2)

    def targets(self):
        return json.load(urllib.request.urlopen("http://127.0.0.1:%d/json" % self.port, timeout=5))

    def page(self, match=None):
        for t in self.targets():
            if t["type"] == "page" and (match is None or match in t["url"]):
                return WS(t["webSocketDebuggerUrl"])
        raise RuntimeError("no page " + str(match))

    def close(self):
        self.proc.kill()


def ev(ws, js, wait=True):
    r = ws.call("Runtime.evaluate", expression=js, awaitPromise=wait, returnByValue=True)
    if "exceptionDetails" in r:
        raise RuntimeError(json.dumps(r["exceptionDetails"])[:400])
    return r["result"].get("value")
