#!/usr/bin/env python3
"""Neon Harbor — multi-source torrent discovery engine."""

from concurrent.futures import ThreadPoolExecutor, as_completed, TimeoutError as FutureTimeoutError
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, quote_plus, urlencode, urlparse
from urllib.request import Request, urlopen
import json
import os
import re
import ssl

ROOT = Path(__file__).resolve().parent
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")

ssl_ctx = ssl.create_default_context()
ssl_ctx.check_hostname = False
ssl_ctx.verify_mode = ssl.CERT_NONE

# ── util ───────────────────────────────────────────────────

def _fetch(url, timeout=10, headers=None):
    h = {"User-Agent": UA, "Accept": "text/html,application/xhtml+xml,application/json,*/*;q=0.9",
         "Accept-Language": "en-US,en;q=0.5"}
    if headers:
        h.update(headers)
    with urlopen(Request(url, headers=h), timeout=timeout, context=ssl_ctx) as r:
        return r.read()

def _fetch_text(url, timeout=10, headers=None):
    return _fetch(url, timeout, headers).decode("utf-8", "replace")

def _fetch_json(url, timeout=10, headers=None):
    return json.loads(_fetch(url, timeout, headers).decode())

def _clean(s):
    s = re.sub(r"<[^>]+>", " ", s)
    s = s.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    s = s.replace("&quot;", '"').replace("&#39;", "'").replace("&#x27;", "'")
    s = s.replace("&nbsp;", " ")
    return re.sub(r"\s+", " ", s).strip()

def _magnet(html):
    m = re.search(r'(magnet:\?[^\s"\'<>]+)', html)
    return m.group(1) if m else None

def _ihash(magnet):
    m = re.search(r"btih:([0-9a-fA-F]{40})", magnet or "")
    return m.group(1).lower() if m else None

def _year(title):
    m = re.search(r"\b(?:19|20)\d{2}\b", title or "")
    return m.group(0) if m else None

def _norm_size(raw):
    raw = raw.strip().upper()
    m = re.match(r"([\d.,]+)\s*(TB|GB|MB|KB|B|GIB|MIB|KIB)", raw)
    if not m:
        return raw
    num = float(m.group(1).replace(",", ""))
    unit = m.group(2).rstrip("I")
    mult = {"B": 1, "KB": 1024, "MB": 1024**2, "GB": 1024**3, "TB": 1024**4}
    size_bytes = int(num * mult.get(unit, 1))
    if size_bytes >= 1024**3:
        return f"{size_bytes / 1024**3:.2f} GB"
    if size_bytes >= 1024**2:
        return f"{size_bytes / 1024**2:.0f} MB"
    if size_bytes >= 1024:
        return f"{size_bytes / 1024:.0f} KB"
    return f"{size_bytes} B"

# ── scrapers ───────────────────────────────────────────────

# === 1337x ===

def _search_1337x(query):
    mirrors = ["https://1337x.to", "https://x1337x.ws", "https://1337xx.to"]
    for base in mirrors:
        try:
            html = _fetch_text(f"{base}/search/{quote_plus(query)}/1/", timeout=15)
            rows = re.findall(r'<tr>.*?</tr>', html, re.DOTALL)
            items = []
            for row in rows:
                nm = re.search(r'<a\s+href="(/torrent/\d+/[^"]+)"[^>]*>(.*?)</a>', row, re.DOTALL)
                if not nm:
                    continue
                title = _clean(nm.group(2))
                detail = f"{base}{nm.group(1)}"
                sd = re.search(r'class="(?:coll-2\s+)?seeds?[^"]*"[^>]*>\s*(\d+)', row, re.IGNORECASE)
                lc = re.search(r'class="(?:coll-3\s+)?leeches?[^"]*"[^>]*>\s*(\d+)', row, re.IGNORECASE)
                sz = re.search(r'(?:coll-4[^>]*>|size[^>]*>)\s*([\d.]+\s*(?:GB|MB|KB|TB|B))', row, re.IGNORECASE)
                if not sz:
                    sz = re.search(r'(\d+\.?\d*\s*(?:GB|MB|KB|TB|B))', row, re.IGNORECASE)
                items.append({
                    "title": title[:200], "details": detail,
                    "seeders": int(sd.group(1)) if sd else 0,
                    "leechers": int(lc.group(1)) if lc else 0,
                    "size": sz.group(1).strip() if sz else "?",
                })
                if len(items) >= 8:
                    break

            def _get_mag(it):
                try:
                    dh = _fetch_text(it["details"], timeout=8)
                    mag = _magnet(dh)
                    if mag:
                        tr = re.search(r'href="(https?://[^"]*\.torrent[^"]*)"', dh, re.IGNORECASE)
                        return {**it, "magnet": mag, "torrent": tr.group(1) if tr else None}
                except Exception:
                    pass
                return None

            out = []
            with ThreadPoolExecutor(max_workers=8) as pool:
                futs = {pool.submit(_get_mag, i): i for i in items}
                for f in as_completed(futs, timeout=25):
                    r = f.result()
                    if r and r.get("magnet"):
                        out.append({
                            "title": r["title"], "magnet": r["magnet"],
                            "torrent": r.get("torrent"), "seeders": r["seeders"],
                            "leechers": r["leechers"], "size": _norm_size(r["size"]),
                            "source": "1337x", "details": r["details"],
                            "year": _year(r["title"]),
                        })
                return out[:6]
        except Exception:
            continue
    return []

# === The Pirate Bay ===

def _search_tpb(query):
    mirrors = ["https://piratebay.live", "https://thehiddenbay.com",
               "https://tpb.party", "https://piratebayproxy.info"]
    for base in mirrors:
        try:
            html = _fetch_text(f"{base}/search/{quote_plus(query)}/1/99/0", timeout=15)
            rows = re.findall(r'<tr>.*?</tr>', html, re.DOTALL)
            out = []
            for row in rows:
                mag = re.search(r'href="(magnet:\?[^"]+)"', row)
                nm = re.search(r'class="det(?:Name|Link)"[^>]*>\s*<a[^>]*>(.*?)</a>', row, re.DOTALL)
                if not nm:
                    continue
                title = _clean(nm.group(1))
                tds = re.findall(r'<td[^>]*>\s*([\d,]+)\s*</td>', row, re.DOTALL)
                sd, lc = 0, 0
                nums = [int(t.replace(",", "")) for t in tds if re.match(r'^[\d,]+$', t.strip())]
                if len(nums) >= 2:
                    sd, lc = nums[-2], nums[-1]
                elif len(nums) == 1:
                    sd = nums[0]
                dl = re.search(r'href="(/torrent/\d+[^"]*)"', row)
                out.append({
                    "title": title[:200],
                    "magnet": mag.group(1) if mag else None,
                    "torrent": None,
                    "seeders": sd, "leechers": lc,
                    "size": "?",
                    "source": "The Pirate Bay",
                    "details": f"{base}{dl.group(1)}" if dl else f"{base}/search/{quote_plus(query)}/1/99/0",
                    "year": _year(title),
                })
                if len(out) >= 8:
                    break
            return out
        except Exception:
            continue
    return []

# === YTS ===

def _search_yts(query):
    mirrors = ["https://yts.lt", "https://yts.mx"]
    for base in mirrors:
        try:
            data = _fetch_json(
                f"{base}/api/v2/list_movies.json?query_term={quote_plus(query)}"
                f"&limit=8&sort_by=download_count", timeout=12)
            movies = data.get("data", {}).get("movies") or []
            out = []
            for m in movies:
                tlist = m.get("torrents") or []
                if not tlist:
                    continue
                best = max(tlist, key=lambda t: t.get("seeds", 0))
                h = tlist[0].get("hash", "")
                title = m.get("title_long") or m.get("title") or ""
                magnet = f"magnet:?xt=urn:btih:{h}&dn={quote(title)}"
                yr = str(m.get("year", ""))
                out.append({
                    "title": title[:200], "magnet": magnet,
                    "torrent": best.get("url"),
                    "seeders": best.get("seeds", 0),
                    "leechers": best.get("peers", 0),
                    "size": _norm_size(best.get("size", "?")),
                    "source": "YTS", "year": yr,
                    "details": m.get("url") or f"{base}/movies/{m.get('id','')}",
                })
                if len(out) >= 6:
                    break
            return out
        except Exception:
            continue
    return []

# === BTDigg ===

def _search_btdig(query):
    try:
        html = _fetch_text(
            f"https://btdig.com/search?q={quote_plus(query)}&order=1", timeout=12)
        blocks = re.split(r'"one_result"', html)[1:]
        out = []
        for blk in blocks[:12]:
            title_match = re.search(
                r'href="(https?://btdig\.com/[a-f0-9]{40}/[^"]+)"[^>]*>\s*<b[^>]*>(.*?)</b>',
                blk, re.DOTALL)
            if not title_match:
                continue
            title = _clean(title_match.group(2))
            detail = title_match.group(1)
            mag = _magnet(blk)
            sz = re.search(r'class="[^"]*size[^"]*"[^>]*>(.*?)</span>', blk)
            if not sz:
                sz = re.search(r'(\d+\.?\d*\s*(?:GB|MB|KB|TB|B))\b', blk, re.IGNORECASE)
            size_str = _clean(sz.group(1)) if sz else "?"
            sd = re.search(r'(\d+)\s+seeds?', blk, re.IGNORECASE)
            lc = re.search(r'(\d+)\s+leech', blk, re.IGNORECASE)
            out.append({
                "title": title[:200], "magnet": mag, "torrent": None,
                "seeders": int(sd.group(1)) if sd else 0,
                "leechers": int(lc.group(1)) if lc else 0,
                "size": _norm_size(size_str),
                "source": "BTDigg", "details": detail,
                "year": _year(title),
            })
            if len(out) >= 8:
                break
        return out
    except Exception:
        return []

# === TorrentGalaxy ===

def _search_tgx(query):
    mirrors = ["https://torrentgalaxy.one"]
    for base in mirrors:
        try:
            html = _fetch_text(
                f"{base}/torrents.php?search={quote_plus(query)}&sort=seeders&order=desc",
                timeout=15)
            rows = re.split(r'<div[^>]*class="tgxtablerow[^"]*"[^>]*>', html)[1:]
            out = []
            q_lower = query.lower()
            for row in rows:
                title_match = re.search(r'class="txlight"[^>]*title="([^"]+)"', row, re.IGNORECASE)
                if not title_match:
                    continue
                title = _clean(title_match.group(1))
                # Must contain search terms
                if not any(w in title.lower() for w in q_lower.split() if len(w) > 2):
                    continue
                mag = _magnet(row)
                sd_match = re.search(r'<font[^>]*color="[^"]*green[^"]*"[^>]*>\s*<b>\s*(\d+)',
                                     row, re.IGNORECASE)
                lc_match = re.search(r'<font[^>]*color="[^"]*(?:#ff0000|red)[^"]*"[^>]*>\s*<b>\s*(\d+)',
                                     row, re.IGNORECASE)
                sz_match = re.search(r'(\d+\.?\d*\s*(?:GB|MB|KB|TB|B))', row, re.IGNORECASE)
                detail_match = re.search(r'href="(/post-detail/[^"]+)"', row)
                out.append({
                    "title": title[:200], "magnet": mag, "torrent": None,
                    "seeders": int(sd_match.group(1)) if sd_match else 0,
                    "leechers": int(lc_match.group(1)) if lc_match else 0,
                    "size": _norm_size(sz_match.group(1)) if sz_match else "?",
                    "source": "TorrentGalaxy",
                    "details": f"{base}{detail_match.group(1)}" if detail_match else "#",
                    "year": _year(title),
                })
                if len(out) >= 8:
                    break
            return out
        except Exception:
            continue
    return []

# ── aggregate ──────────────────────────────────────────────

SOURCES = [
    ("1337x", _search_1337x),
    ("The Pirate Bay", _search_tpb),
    ("YTS", _search_yts),
    ("BTDigg", _search_btdig),
    ("TorrentGalaxy", _search_tgx),
]

def search_all(query):
    safe = re.sub(r"[^\w\s'\-&\.]", " ", query).strip()
    if not safe:
        return []

    all_results = []
    with ThreadPoolExecutor(max_workers=len(SOURCES)) as pool:
        futs = {pool.submit(fn, safe): name for name, fn in SOURCES}
        for f in as_completed(futs, timeout=60):
            name = futs[f]
            try:
                results = f.result(timeout=50)
                if results:
                    all_results.extend(results)
            except (FutureTimeoutError, Exception):
                pass

    seen = set()
    uniq = []
    for item in all_results:
        key = _ihash(item.get("magnet"))
        if not key:
            key = item.get("title", "").strip().lower()
        if key and key not in seen:
            seen.add(key)
            uniq.append(item)

    uniq.sort(key=lambda x: x.get("seeders", 0) or 0, reverse=True)
    return uniq[:40]

# ── http server ────────────────────────────────────────────

class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT / "static"), **kwargs)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/search":
            qs = parse_qs(parsed.query)
            query = qs.get("q", [""])[0][:200]
            try:
                results = search_all(query)
                self.send_json({"results": results, "count": len(results)})
            except Exception as exc:
                self.send_json({
                    "error": "The search engine could not be reached. Try again shortly.",
                    "detail": str(exc),
                }, 502)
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
    print(f"Neon Harbor running at http://localhost:{port}")
    print(f"Sources: {', '.join(name for name, _ in SOURCES)}")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
