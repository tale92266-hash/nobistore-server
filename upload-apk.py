#!/usr/bin/env python3
"""Upload/replace an APK asset on the nobistore-server "apps" GitHub Release.

Usage: upload-apk.py <apk-path> [asset-name]
Creates the release (tag "apps") if missing, deletes a same-name asset first,
uploads the file, and verifies the returned size/state. Never prints the token.
"""
import json, os, sys, urllib.request, urllib.error, urllib.parse
sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import add_surrogate_to_request, read_json_response

OWNER, REPO, TAG = "tale92266-hash", "nobistore-server", "apps"
CRED = "custom.github-pat"
HOSTS = ["api.github.com", "uploads.github.com"]


def call(method, url, body=None, raw_file=None, content_type=None, timeout=120):
    if raw_file:
        data = open(raw_file, "rb").read()
    elif body is not None:
        data = json.dumps(body).encode()
    else:
        data = None
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "muse-nobistore"}
    if content_type:
        headers["Content-Type"] = content_type
    elif body is not None:
        headers["Content-Type"] = "application/json"
    if data is not None:
        headers["Content-Length"] = str(len(data))
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    add_surrogate_to_request(req, CRED, allowed_hosts=HOSTS)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            txt = resp.read().decode(errors="replace")
            return resp.status, (json.loads(txt) if txt.strip() else {})
    except urllib.error.HTTPError as e:
        txt = e.read().decode(errors="replace")
        try:
            return e.code, json.loads(txt)
        except Exception:
            return e.code, {"message": txt[:300]}


def get_or_create_release():
    s, d = call("GET", f"https://api.github.com/repos/{OWNER}/{REPO}/releases/tags/{TAG}")
    if s == 200:
        return d
    s, d = call("POST", f"https://api.github.com/repos/{OWNER}/{REPO}/releases", {
        "tag_name": TAG, "name": "NobiStore apps",
        "body": "APK assets served to the NobiStore app for in-app download + install. "
                "Catalog: https://raw.githubusercontent.com/tale92266-hash/nobistore-server/main/catalog.json",
        "draft": False, "prerelease": False})
    if s != 201:
        print(json.dumps({"error": "create release failed", "http": s, "detail": d.get("message")}))
        sys.exit(1)
    return d


def main():
    if len(sys.argv) < 2:
        print(__doc__); sys.exit(1)
    path = os.path.expanduser(sys.argv[1])
    name = sys.argv[2] if len(sys.argv) > 2 else os.path.basename(path)
    size = os.path.getsize(path)
    rel = get_or_create_release()
    for a in rel.get("assets", []):
        if a["name"] == name:
            s, d = call("DELETE", f"https://api.github.com/repos/{OWNER}/{REPO}/releases/assets/{a['id']}")
            print(f"deleted old asset {name} (http {s})")
    upload_url = rel["upload_url"].split("{")[0] + "?name=" + urllib.parse.quote(name)
    s, d = call("POST", upload_url, raw_file=path,
                content_type="application/vnd.android.package-archive", timeout=1800)
    ok = s == 201 and d.get("state") == "uploaded" and d.get("size") == size
    print(json.dumps({"asset": name, "http": s, "state": d.get("state"),
                      "size": d.get("size"), "expected": size, "ok": ok,
                      "url": d.get("browser_download_url"),
                      "error": None if ok else d.get("message")}))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
