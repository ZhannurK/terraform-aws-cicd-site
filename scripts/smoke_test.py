"""Check that the live site serves this commit and is locked down.

Usage:
    python -m scripts.smoke_test --url https://dxxxx.cloudfront.net --bucket BUCKET
"""

import argparse
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

REQUIRED_HEADERS = ("strict-transport-security", "content-security-policy")


@dataclass(frozen=True)
class Response:
    status: int
    headers: dict[str, str]
    body: bytes


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch(url: str) -> Response:
    """GET a URL. Any HTTP status is a normal result and redirects are not followed."""
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        reply = opener.open(url, timeout=10)
    except urllib.error.HTTPError as error:
        reply = error
    with reply:
        headers = {name.lower(): value for name, value in reply.headers.items()}
        return Response(reply.status, headers, reply.read())


def check_site(
    base_url: str, index_html: bytes, bucket: str, fetch: Callable[[str], Response]
) -> list[str]:
    """Return a description of every problem found; an empty list means healthy."""
    failures = []

    home = fetch(f"{base_url}/")
    if home.status != 200:
        failures.append(f"home page: expected 200, got {home.status}")
    elif home.body != index_html:
        failures.append("home page: content differs from this commit")
    for name in REQUIRED_HEADERS:
        if not home.headers.get(name):
            failures.append(f"home page: header {name} is missing")

    plain = fetch(f"{base_url.replace('https://', 'http://', 1)}/")
    location = plain.headers.get("location", "")
    if plain.status not in (301, 302, 307, 308) or not location.startswith(base_url):
        failures.append(f"http: expected a redirect to {base_url}, got {plain.status}")

    missing = fetch(f"{base_url}/does-not-exist")
    if missing.status != 404:
        failures.append(f"missing page: expected 404, got {missing.status}")

    direct = fetch(f"https://{bucket}.s3.amazonaws.com/index.html")
    if direct.status != 403:
        failures.append(f"bucket may be public: direct S3 request got {direct.status}, expected 403")

    return failures


def run_with_retries(
    check: Callable[[], list[str]],
    attempts: int = 10,
    delay: float = 15,
    sleep: Callable[[float], None] = time.sleep,
) -> list[str]:
    """Repeat the check: CloudFront edges take a while to pick up a change."""
    failures = []
    for attempt in range(1, attempts + 1):
        try:
            failures = check()
        except OSError as error:  # URLError and timeouts are OSErrors
            failures = [f"network error: {error}"]
        if not failures:
            return []
        if attempt < attempts:
            print(f"attempt {attempt}/{attempts}: {'; '.join(failures)}")
            sleep(delay)
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", required=True)
    parser.add_argument("--bucket", required=True)
    parser.add_argument("--index", type=Path, default=Path("site/index.html"))
    args = parser.parse_args(argv)

    base_url = args.url.rstrip("/")
    index_html = args.index.read_bytes()
    failures = run_with_retries(
        lambda: check_site(base_url, index_html, args.bucket, fetch),
        sleep=time.sleep,
    )
    for failure in failures:
        print(f"FAIL {failure}", file=sys.stderr)
    if not failures:
        print(f"OK {base_url} serves this commit")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
