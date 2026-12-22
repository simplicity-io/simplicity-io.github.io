"""Tells IndexNow (Bing and others) which pages changed, once GitHub Pages serves the new version.

    python3 scripts/indexnow.py <old commit> <new commit> [--dry-run]

Run by .github/workflows/indexnow.yml after a push to main. The key is public by design: the file <key>.txt at the
site root proves the site is ours. Only the changed page addresses are sent. https://www.indexnow.org/documentation
"""
import glob
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

SITE = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
HOST = "simplicity-io.github.io"
WAIT_S = 10 * 60         # for all pages together; a Pages build takes a minute or two


def find_key():
    for path in glob.glob(os.path.join(SITE, "*.txt")):
        name = os.path.basename(path)[:-4]
        if re.fullmatch(r"[0-9a-f]{32}", name) and open(path, encoding="utf-8").read().strip() == name:
            return name
    sys.exit("no IndexNow key file (<32 hex digits>.txt) at the site root")


def changed(old, new):
    """(url, file or None when deleted) for each changed page."""
    if not old.strip("0"):      # a new branch or a manual run has no previous commit
        old = new + "~1"
    out = subprocess.run(["git", "diff", "--no-renames", "--name-status", old, new], cwd=SITE, check=True,
                         capture_output=True, text=True).stdout
    pages = []
    for line in out.splitlines():
        status, path = line.split("\t", 1)
        if path != "index.html" and not path.endswith("/index.html"):
            continue
        pages.append(("https://%s/%s" % (HOST, path[:-len("index.html")]), None if status == "D" else path))
    return pages


def get(url):
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            return r.read()
    except (urllib.error.URLError, TimeoutError):
        return None


def wait_until_live(url, want, end):
    while time.time() < end:
        body = get(url)
        if body is not None and body.strip() == want.strip():
            return True
        time.sleep(20)
    return False


def main():
    args = [a for a in sys.argv[1:] if a != "--dry-run"]
    pages = changed(args[0], args[1])
    if not pages:
        print("no page changed")
        return
    key = find_key()
    body = {"host": HOST, "key": key, "urlList": [u for u, _ in pages]}
    print(json.dumps(body["urlList"], indent=1))
    if "--dry-run" in sys.argv:
        return
    end = time.time() + WAIT_S
    live = wait_until_live("https://%s/%s.txt" % (HOST, key), key.encode(), end)
    for url, path in pages:
        if live and path:
            with open(os.path.join(SITE, path), "rb") as f:
                live = wait_until_live(url, f.read(), end)
    if not live:        # for example a newer push replaced this version; the addresses are still worth a visit
        print("::warning::the site doesn't match this commit after %d minutes; sending anyway" % (WAIT_S // 60))
    req = urllib.request.Request("https://api.indexnow.org/indexnow", json.dumps(body).encode(),
                                 {"Content-Type": "application/json; charset=utf-8"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            print("IndexNow answered", r.status)      # 200 received, 202 received and key check pending
    except urllib.error.HTTPError as e:
        if e.code == 429:
            print("::warning::IndexNow asked us to slow down (429); search engines will find the pages by themselves")
            return
        sys.exit("IndexNow refused the request: %d %s" % (e.code, e.read()[:300]))


if __name__ == "__main__":
    main()
