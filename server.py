#!/usr/bin/env python3
"""Neon Harbor: a tiny, dependency-free legal torrent discovery app."""

from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urlencode, urlparse
from urllib.request import Request, urlopen
import hashlib
import json
import os
import re

ROOT = Path(__file__).resolve().parent
IA = "https://archive.org"
USER_AGENT = "NeonHarbor/1.0 (legal torrent discovery client)"


def fetch(url, timeout=12):
    req = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json,*/*"})
    with urlopen(req, timeout=timeout) as response:
        return response.read()


def bdecode(data, pos=0):
    start = data[pos:pos + 1]
    if start == b"i":
        end = data.index(b"e", pos)
        return int(data[pos + 1:end]), end + 1
    if start == b"l":
        out, pos = [], pos + 1
        while data[pos:pos + 1] != b"e":
            value, pos = bdecode(data, pos)
            out.append(value)
        return out, pos + 1
    if start == b"d":
        out, pos = {}, pos + 1
        while data[pos:pos + 1] != b"e":
            key, pos = bdecode(data, pos)
            value, pos = bdecode(data, pos)
            out[key] = value
        return out, pos + 1
    colon = data.index(b":", pos)
    size = int(data[pos:colon])
    begin = colon + 1
    return data[begin:begin + size], begin + size


def bencode(value):
    if isinstance(value, int):
        return b"i" + str(value).encode() + b"e"
    if isinstance(value, bytes):
        return str(len(value)).encode() + b":" + value
    if isinstance(value, list):
        return b"l" + b"".join(bencode(v) for v in value) + b"e"
    if isinstance(value, dict):
        return b"d" + b"".join(bencode(k) + bencode(value[k]) for k in sorted(value)) + b"e"
    raise TypeError(type(value))


def as_text(value):
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return str(value)


def torrent_details(identifier):
    torrent_url = f"{IA}/download/{quote(identifier)}/{quote(identifier)}_archive.torrent"
    try:
        raw = fetch(torrent_url)
        meta, _ = bdecode(raw)
        info_hash = hashlib.sha1(bencode(meta[b"info"])).hexdigest()
        name = as_text(meta[b"info"].get(b"name", identifier))
        trackers = []
        if b"announce" in meta:
            trackers.append(as_text(meta[b"announce"]))
        for tier in meta.get(b"announce-list", []):
            for tracker in tier if isinstance(tier, list) else [tier]:
                tracker = as_text(tracker)
                if tracker not in trackers:
                    trackers.append(tracker)
        params = ["xt=urn:btih:" + info_hash, "dn=" + name]
        params.extend("tr=" + t for t in trackers[:5])
        return {
            "torrent": torrent_url,
            "magnet": "magnet:?" + "&".join(quote(p, safe="=:/?&") for p in params),
            "seeders": None,
            "leechers": None,
            "health": "Tracker stats unavailable",
        }
    except (HTTPError, URLError, ValueError, KeyError, TimeoutError):
        return None


def normalize_year(value):
    if isinstance(value, list):
        value = value[0] if value else ""
    match = re.search(r"(?:18|19|20)\d{2}", str(value or ""))
    return match.group(0) if match else "—"


def search_archive(query, year=""):
    safe = re.sub(r"[^\w\s'\-]", " ", query).strip()
    if not safe:
        return []
    terms = [f'title:("{safe}")', "mediatype:movies", "(collection:feature_films OR collection:opensource_movies)"]
    if year and re.fullmatch(r"\d{4}", year):
        terms.append(f"year:{year}")
    params = urlencode({
        "q": " AND ".join(terms),
        "fl[]": ["identifier", "title", "year", "description", "downloads", "creator"],
        "rows": 18,
        "page": 1,
        "output": "json",
        "sort[]": "downloads desc",
    }, doseq=True)
    payload = json.loads(fetch(f"{IA}/advancedsearch.php?{params}").decode())
    docs = payload.get("response", {}).get("docs", [])

    def build(doc):
        identifier = doc.get("identifier", "")
        torrent = torrent_details(identifier)
        if not torrent:
            return None
        description = doc.get("description", "")
        if isinstance(description, list):
            description = description[0] if description else ""
        description = re.sub(r"<[^>]+>", " ", str(description))
        description = re.sub(r"\s+", " ", description).strip()
        creator = doc.get("creator", "Community upload")
        if isinstance(creator, list):
            creator = ", ".join(map(str, creator[:2]))
        return {
            "id": identifier,
            "title": doc.get("title", identifier),
            "year": normalize_year(doc.get("year")),
            "description": description[:220] or "Open-access moving image from the Internet Archive.",
            "creator": creator,
            "downloads": int(doc.get("downloads", 0) or 0),
            "source": "Internet Archive",
            "details": f"{IA}/details/{quote(identifier)}",
            **torrent,
        }

    with ThreadPoolExecutor(max_workers=8) as pool:
        return [item for item in pool.map(build, docs) if item][:12]


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT / "static"), **kwargs)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/search":
            qs = parse_qs(parsed.query)
            query = qs.get("q", [""])[0][:100]
            year = qs.get("year", [""])[0][:4]
            try:
                results = search_archive(query, year)
                self.send_json({"results": results, "count": len(results)})
            except Exception as exc:
                self.send_json({"error": "The source could not be reached. Try again shortly.", "detail": str(exc)}, 502)
            return
        super().do_GET()

    def send_json(self, payload, status=200):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        print(f"[{self.log_date_time_string()}] {fmt % args}")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8787"))
    print(f"Neon Harbor is running at http://localhost:{port}")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
