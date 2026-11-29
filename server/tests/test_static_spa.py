from pathlib import Path
from fastapi import FastAPI
from fastapi.testclient import TestClient
from server.app.main import mount_frontend


def _client_with_dist(tmp_path: Path) -> TestClient:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html><body>SPA_OK</body></html>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log('ok');", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("SECRET", encoding="utf-8")

    test_app = FastAPI()

    @test_app.get("/api/ping")
    def ping():
        return {"ok": True}

    mount_frontend(test_app, dist)
    return TestClient(test_app)


def test_serves_index_assets_and_spa_routes(tmp_path):
    c = _client_with_dist(tmp_path)
    assert c.get("/").status_code == 200 and "SPA_OK" in c.get("/").text
    assert c.get("/assets/app.js").status_code == 200 and "console.log" in c.get("/assets/app.js").text
    assert c.get("/versions").status_code == 200 and "SPA_OK" in c.get("/versions").text
    assert c.get("/api/ping").json() == {"ok": True}


def test_api_404_returns_json_and_blocks_traversal(tmp_path):
    c = _client_with_dist(tmp_path)
    for p in ("/api/nonexistent", "/api/v1/missing", "/api"):
        r = c.get(p)
        assert r.status_code == 404 and r.headers["content-type"].startswith("application/json"), p
        assert "SPA_OK" not in r.text
    secret = str(tmp_path / "secret.txt").replace("\\", "/")
    for p in ("/%2e%2e/secret.txt", "/../secret.txt", "/assets/../../secret.txt",
              "/assets/%2e%2e/%2e%2e/secret.txt", "/%2e%2e%2fsecret.txt", "//" + secret.lstrip("/"),
              "/" + secret, "/..%5csecret.txt"):
        r = c.get(p)
        # either blocked or SPA fallback; never the secret file itself
        assert r.text != "SECRET" and "SECRET" not in r.text, p
        assert r.status_code == 404 or "SPA_OK" in r.text, p


def test_non_get_unknown_api_returns_404_json(tmp_path):
    c = _client_with_dist(tmp_path)
    for r in (c.post("/api/missing"), c.put("/api/missing"), c.delete("/api/v1/missing")):
        assert r.status_code == 404 and r.headers["content-type"].startswith("application/json"), r.request
        assert "SPA_OK" not in r.text


def test_traversal_guard_directly(tmp_path):
    c = _client_with_dist(tmp_path)
    # bypass URL normalisation: call the registered route with a raw '..' path param
    route = [r for r in c.app.routes if getattr(r, "path", "") == "/{full_path:path}"][0]
    resp = route.endpoint("../secret.txt")
    assert Path(getattr(resp, "path", "")).name == "index.html"


def test_unc_like_paths_never_touch_filesystem(tmp_path, monkeypatch):
    c = _client_with_dist(tmp_path)
    route = [r for r in c.app.routes if getattr(r, "path", "") == "/{full_path:path}"][0]

    def boom(*a, **k):
        raise AssertionError("filesystem call on request input")

    # on Windows resolve()/is_file() of '\\host\share' would trigger SMB access, so they must never run
    monkeypatch.setattr(Path, "resolve", boom)
    monkeypatch.setattr(Path, "is_file", boom)
    for p in ("//x.invalid/s/f", "\\\\x.invalid\\s\\f"):
        assert Path(route.endpoint(p).path).name == "index.html", p
    for p in ("/%2F%2Fx.invalid%2Fs%2Ff", "/%5C%5Cx.invalid%5Cs%5Cf"):
        r = c.get(p)
        assert r.status_code == 200 and "SPA_OK" in r.text and "SECRET" not in r.text, p


def test_noop_without_dist(tmp_path):
    a = FastAPI()
    mount_frontend(a, tmp_path / "missing")
    assert TestClient(a).get("/").status_code == 404
