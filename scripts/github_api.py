#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["pynacl"]
# ///
"""Minimal GitHub REST helper for the corpus mirror (draft release, repo secret).

  github_api.py draft-release --tag T --name N --asset FILE
  github_api.py set-secret NAME --from-file PATH

The token comes from `git credential fill` into memory only. It is never
printed, logged, written to disk or passed on a command line.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

REPO = "MarcoAyman/Footnote.ai"
API = "https://api.github.com"
UPLOADS = "https://uploads.github.com"
UA = "footnote-github-api/0.1"


class GitHub:
    """Small authenticated client; the token lives only in this object."""

    def __init__(self) -> None:
        out = subprocess.run(
            ["git", "credential", "fill"],
            input="protocol=https\nhost=github.com\n\n",
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        kv = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
        self._token = kv["password"]

    def call(
        self,
        method: str,
        url: str,
        body: bytes | None = None,
        ctype: str = "application/json",
        raw: bool = False,
    ):
        req = urllib.request.Request(
            url,
            data=body,
            method=method,
            headers={
                "Authorization": f"Bearer {self._token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": UA,
                "Content-Type": ctype,
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                data = r.read()
        except urllib.error.HTTPError as e:
            sys.exit(
                f"HTTP {e.code} for {method} {url.split('?')[0]}: {e.read()[:200].decode('utf-8', 'replace')}"
            )
        if raw:
            return data
        return json.loads(data) if data else None

    def j(self, method: str, path: str, obj=None):
        return self.call(method, API + path, None if obj is None else json.dumps(obj).encode())

    # ---- releases -------------------------------------------------------
    def draft_release(self, tag: str, name: str, asset: Path) -> dict:
        sha = hashlib.sha256(asset.read_bytes()).hexdigest()
        body = (
            f"German corpus mirror for Footnote.ai (v1).\n\nsha256 of {asset.name}: `{sha}`\n\n"
            "Contains redistributable documents only; see NOTICE.md inside the archive."
        )
        rel = next(
            (
                r
                for r in self.j("GET", f"/repos/{REPO}/releases?per_page=100")
                if r["draft"] and r["tag_name"] == tag
            ),
            None,
        )
        if rel is None:
            rel = self.j(
                "POST",
                f"/repos/{REPO}/releases",
                {"tag_name": tag, "name": name, "body": body, "draft": True},
            )
        else:
            rel = self.j("PATCH", f"/repos/{REPO}/releases/{rel['id']}", {"name": name, "body": body})
        size = asset.stat().st_size
        for a in rel.get("assets", []):
            if a["name"] == asset.name:
                if a["size"] == size:
                    return rel
                self.j("DELETE", f"/repos/{REPO}/releases/assets/{a['id']}")
        q = urllib.parse.urlencode({"name": asset.name})
        self.call(
            "POST",
            f"{UPLOADS}/repos/{REPO}/releases/{rel['id']}/assets?{q}",
            asset.read_bytes(),
            "application/zstd",
        )
        return self.j("GET", f"/repos/{REPO}/releases/{rel['id']}")

    def asset_download(self, asset_id: int) -> bytes:
        """Download an asset through the API (works for draft releases)."""
        req = urllib.request.Request(
            f"{API}/repos/{REPO}/releases/assets/{asset_id}",
            headers={
                "Authorization": f"Bearer {self._token}",
                "Accept": "application/octet-stream",
                "User-Agent": UA,
            },
        )
        with urllib.request.urlopen(req, timeout=600) as r:
            return r.read()

    # ---- secrets --------------------------------------------------------
    def set_secret(self, name: str, value: bytes) -> None:
        from nacl import encoding, public

        key = self.j("GET", f"/repos/{REPO}/actions/secrets/public-key")
        pk = public.PublicKey(key["key"].encode(), encoding.Base64Encoder())
        sealed = public.SealedBox(pk).encrypt(value)
        self.j(
            "PUT",
            f"/repos/{REPO}/actions/secrets/{name}",
            {"encrypted_value": base64.b64encode(sealed).decode(), "key_id": key["key_id"]},
        )

    def secret_names(self) -> list[str]:
        return [s["name"] for s in self.j("GET", f"/repos/{REPO}/actions/secrets")["secrets"]]


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("draft-release")
    d.add_argument("--tag", required=True)
    d.add_argument("--name", required=True)
    d.add_argument("--asset", type=Path, required=True)
    s = sub.add_parser("set-secret")
    s.add_argument("name")
    s.add_argument("--from-file", type=Path, required=True)
    a = ap.parse_args()
    gh = GitHub()
    if a.cmd == "draft-release":
        rel = gh.draft_release(a.tag, a.name, a.asset)
        for x in rel["assets"]:
            print(
                f"release id={rel['id']} draft={rel['draft']} asset={x['name']} size={x['size']} id={x['id']}"
            )
    else:
        gh.set_secret(a.name, a.from_file.read_bytes())
        print(f"secret {a.name} set")


if __name__ == "__main__":
    main()
