"""Testhjälp: isolerad datakatalog och server på slumpad loopback-port."""
import http.cookiejar
import json
import os
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
XLSX = os.path.join(ROOT, "testdata", "fiktiv-ekonomi.xlsx")
PASSWORD = "testlosen-fiktivt-1"


def kr(x):
    return int(round(x * 100))


class TempDataMixin:
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="me-test-")
        self._old = os.environ.get("DATA_DIR")
        os.environ["DATA_DIR"] = self.tmp
        os.environ.pop("BACKUP_DIR", None)
        from app import db, security
        security.reset_failures()
        db.init_db()
        self.conn = db.connect()

    def tearDown(self):
        self.conn.close()
        if self._old is None:
            os.environ.pop("DATA_DIR", None)
        else:
            os.environ["DATA_DIR"] = self._old
        shutil.rmtree(self.tmp, ignore_errors=True)


class Client:
    def __init__(self, base):
        self.base = base
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.csrf = None
        self.item_versions = {}
        self.record_versions = {}

    def req(self, method, path, body=None, raw=None, headers=None, csrf=True):
        h = dict(headers or {})
        # Som webbläsaren använder vi bara versioner som den här klienten har sett.
        if path in self.item_versions:
            h.setdefault("If-Match", self.item_versions[path])
        record = path.split("?")[0].removesuffix("/balances").removesuffix("/book").removesuffix("/prices")
        if record in self.record_versions:
            h.setdefault("If-Match", self.record_versions[record])
        data = None
        if raw is not None:
            data = raw
            h.setdefault("Content-Type", "application/octet-stream")
        elif body is not None:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        if csrf and self.csrf and method != "GET":
            h["X-CSRF-Token"] = self.csrf
        r = urllib.request.Request(self.base + path, data=data, method=method, headers=h)
        try:
            with self.opener.open(r) as resp:
                ct = resp.headers.get("Content-Type", "")
                b = resp.read()
                result = json.loads(b) if "json" in ct else b
                if isinstance(result, dict) and "status_revision" in result:
                    for item in result["items"]:
                        self.item_versions[f"/api/items/{item['id']}"] = f'"{item["revision"]}"'
                if isinstance(result, dict):
                    for key in ("accounts", "calcs", "debts", "archived_debts", "subscriptions"):
                        for row in result.get(key, []) if isinstance(result.get(key), list) else []:
                            if isinstance(row, dict) and "revision" in row:
                                route = key.removeprefix("archived_")
                                version = f'"{row["revision"]}"'
                                self.record_versions[f"/api/{route}/{row['id']}"] = version
                                if route == "subscriptions":
                                    for price in row["prices"]:
                                        self.record_versions[f"/api/sub-prices/{price['id']}"] = version
                return resp.status, result, resp.headers
        except urllib.error.HTTPError as e:
            b = e.read()
            try:
                return e.code, json.loads(b), e.headers
            except ValueError:
                return e.code, b, e.headers

    def setup(self, user="testare", pw=PASSWORD):
        s, d, _ = self.req("POST", "/api/setup", {"username": user, "password": pw})
        assert s == 200, d
        self.csrf = d["csrf"]
        return d

    def login(self, user="testare", pw=PASSWORD):
        s, d, _ = self.req("POST", "/api/login", {"username": user, "password": pw})
        if s == 200:
            self.csrf = d["csrf"]
        return s, d


class ServerMixin(TempDataMixin):
    def setUp(self):
        super().setUp()
        from app import server
        self.httpd = server.make_server("127.0.0.1", 0)  # slumpad port, aldrig fast testport
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.c = Client(self.base)

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        super().tearDown()


__all__ = ["TempDataMixin", "ServerMixin", "Client", "kr", "XLSX", "PASSWORD", "unittest"]
