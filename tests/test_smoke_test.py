import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.error import URLError

import pytest

from scripts import smoke_test
from scripts.smoke_test import Response, check_site, fetch, run_with_retries

BASE = "https://d111111abcdef8.cloudfront.net"
BUCKET = "devops-portfolio-site-test"
INDEX = b"<h1>home</h1>"
HEADERS = {
    "strict-transport-security": "max-age=31536000",
    "content-security-policy": "default-src 'none'",
}


def healthy_site():
    return {
        f"{BASE}/": Response(200, HEADERS, INDEX),
        "http://d111111abcdef8.cloudfront.net/": Response(301, {"location": f"{BASE}/"}, b""),
        f"{BASE}/does-not-exist": Response(404, HEADERS, b"not found"),
        f"https://{BUCKET}.s3.amazonaws.com/index.html": Response(403, {}, b""),
    }


def check(responses):
    return check_site(BASE, INDEX, BUCKET, responses.__getitem__)


def test_healthy_site_has_no_failures():
    assert check(healthy_site()) == []


@pytest.mark.parametrize(
    ("url", "response", "message"),
    [
        (f"{BASE}/", Response(500, HEADERS, INDEX), "expected 200"),
        (f"{BASE}/", Response(200, HEADERS, b"old"), "differs"),
        (f"{BASE}/", Response(200, {**HEADERS, "strict-transport-security": ""}, INDEX), "strict-transport-security"),
        (f"{BASE}/", Response(200, {**HEADERS, "content-security-policy": ""}, INDEX), "content-security-policy"),
        ("http://d111111abcdef8.cloudfront.net/", Response(200, {}, INDEX), "redirect"),
        (
            "http://d111111abcdef8.cloudfront.net/",
            Response(301, {"location": "http://elsewhere.example/"}, b""),
            "redirect",
        ),
        (f"{BASE}/does-not-exist", Response(200, HEADERS, INDEX), "expected 404"),
        (f"https://{BUCKET}.s3.amazonaws.com/index.html", Response(200, {}, INDEX), "public"),
    ],
)
def test_each_problem_is_reported(url, response, message):
    failures = check({**healthy_site(), url: response})
    assert len(failures) == 1
    assert message in failures[0]


def test_retries_until_the_new_version_is_live():
    outcomes = [["old version"], ["old version"], []]
    delays = []
    assert run_with_retries(lambda: outcomes.pop(0), delay=15, sleep=delays.append) == []
    assert outcomes == []
    assert delays == [15, 15]


def test_gives_up_with_the_last_failures():
    delays = []
    assert run_with_retries(lambda: ["broken"], attempts=3, sleep=delays.append) == ["broken"]
    assert len(delays) == 2


def test_network_error_counts_as_a_failed_attempt():
    outcomes = [URLError("no DNS yet"), TimeoutError("slow"), []]

    def flaky():
        outcome = outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    assert run_with_retries(flaky, sleep=lambda _: None) == []


@pytest.fixture
def server():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/redirect":
                self.send_response(301)
                self.send_header("Location", "/")
                self.end_headers()
                return
            self.send_response(200 if self.path == "/" else 404)
            self.send_header("X-Test", "yes")
            self.end_headers()
            self.wfile.write(b"body")

        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()
    httpd.server_close()


def test_fetch_returns_status_body_and_lowercase_headers(server):
    response = fetch(f"{server}/")
    assert (response.status, response.body) == (200, b"body")
    assert response.headers["x-test"] == "yes"


def test_fetch_does_not_raise_on_404(server):
    assert fetch(f"{server}/missing").status == 404


def test_fetch_does_not_follow_redirects(server):
    response = fetch(f"{server}/redirect")
    assert response.status == 301
    assert response.headers["location"] == "/"


def test_cli_exit_code_reflects_the_result(monkeypatch, tmp_path, capsys):
    index = tmp_path / "index.html"
    index.write_bytes(INDEX)
    args = ["--url", f"{BASE}/", "--bucket", BUCKET, "--index", str(index)]
    monkeypatch.setattr(smoke_test.time, "sleep", lambda _: None)

    monkeypatch.setattr(smoke_test, "fetch", healthy_site().__getitem__)
    assert smoke_test.main(args) == 0

    broken = {**healthy_site(), f"{BASE}/": Response(200, HEADERS, b"old")}
    monkeypatch.setattr(smoke_test, "fetch", broken.__getitem__)
    assert smoke_test.main(args) == 1
    assert "differs" in capsys.readouterr().err
