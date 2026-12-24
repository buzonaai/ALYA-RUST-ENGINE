"""Real research: Wikipedia (no key) and Brave Search (key required), then reading the top pages.

Network rules: only http and https; addresses on this computer or the local network are refused unless the caller
allows them (tests use a local fixture server). Results carry their source links. Nothing fetched is executed.
"""

from __future__ import annotations

import ipaddress
import json
import re
import socket
import urllib.parse
import urllib.request
from html.parser import HTMLParser

USER_AGENT = "Alya/3.0 (personal assistant on Windows; research request)"
WIKI_BASE = "https://{lang}.wikipedia.org/w/api.php"
BRAVE_BASE = "https://api.search.brave.com/res/v1/web/search"


def check_url(url: str, allow_private: bool = False) -> None:
    parts = urllib.parse.urlparse(url)
    if parts.scheme not in ("http", "https"):
        raise ValueError("only web addresses (http or https) can be read")
    host = parts.hostname or ""
    if not host:
        raise ValueError("that web address has no host name")
    if allow_private:
        return
    if host.lower() in ("localhost",):
        raise ValueError("local addresses are not read")
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return                           # unknown host: the request itself will report it
    for info in infos:
        addr = ipaddress.ip_address(info[4][0])
        if addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_reserved:
            raise ValueError("addresses on this computer or the local network are not read")


def _get(url: str, *, timeout: float = 10.0, max_bytes: int = 2_000_000, headers: dict | None = None,
         allow_private: bool = False) -> tuple[str, str]:
    check_url(url, allow_private)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        ctype = resp.headers.get("Content-Type", "")
        raw = resp.read(max_bytes)
    return raw.decode("utf-8", "ignore"), ctype


def _strip_tags(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text or "").replace("&quot;", '"').replace("&amp;", "&").strip()


def wikipedia_search(query: str, *, lang: str = "en", limit: int = 3, base: str | None = None,
                     allow_private: bool = False) -> list[dict]:
    url = (base or WIKI_BASE.format(lang=lang)) + "?" + urllib.parse.urlencode(
        {"action": "query", "list": "search", "srsearch": query, "srlimit": limit, "format": "json"})
    body, _ = _get(url, allow_private=allow_private)
    hits = json.loads(body).get("query", {}).get("search", [])
    return [{"title": h["title"], "snippet": _strip_tags(h.get("snippet", "")),
             "url": "https://%s.wikipedia.org/wiki/%s" % (lang, urllib.parse.quote(h["title"].replace(" ", "_")))}
            for h in hits[:limit]]


def wikipedia_extract(title: str, *, lang: str = "en", base: str | None = None, allow_private: bool = False,
                      max_chars: int = 3000) -> dict:
    url = (base or WIKI_BASE.format(lang=lang)) + "?" + urllib.parse.urlencode(
        {"action": "query", "prop": "extracts", "explaintext": 1, "redirects": 1, "titles": title, "format": "json"})
    body, _ = _get(url, allow_private=allow_private)
    pages = json.loads(body).get("query", {}).get("pages", {})
    page = next(iter(pages.values()), {})
    text = (page.get("extract") or "").strip()
    return {"title": page.get("title", title), "text": text[:max_chars], "url": "https://%s.wikipedia.org/wiki/%s"
            % (lang, urllib.parse.quote(page.get("title", title).replace(" ", "_")))}


def brave_search(query: str, api_key: str, *, count: int = 5, base: str | None = None,
                 allow_private: bool = False) -> list[dict]:
    if not api_key:
        raise ValueError("no Brave Search key is set, so only Wikipedia can be searched")
    url = (base or BRAVE_BASE) + "?" + urllib.parse.urlencode({"q": query, "count": count})
    body, _ = _get(url, headers={"X-Subscription-Token": api_key, "Accept": "application/json"},
                   allow_private=allow_private)
    results = json.loads(body).get("web", {}).get("results", [])
    return [{"title": _strip_tags(r.get("title", "")), "url": r.get("url", ""),
             "snippet": _strip_tags(r.get("description", ""))} for r in results[:count] if r.get("url")]


class _PageText(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "head", "nav", "footer"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title, self.parts, self._skip, self._in_title = "", [], 0, False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip += 1
        if tag == "title":
            self._in_title = True

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip:
            self._skip -= 1
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self._skip and data.strip():
            self.parts.append(data.strip())


def fetch_page(url: str, *, allow_private: bool = False, max_chars: int = 4000) -> dict:
    html, ctype = _get(url, allow_private=allow_private)
    if "html" not in ctype and "text" not in ctype:
        raise ValueError("that page is not a readable web page")
    parser = _PageText()
    parser.feed(html)
    text = re.sub(r"\s+", " ", " ".join(parser.parts)).strip()
    return {"url": url, "title": parser.title.strip(), "text": text[:max_chars], "truncated": len(text) > max_chars}


def research(query: str, *, brave_key: str = "", allow_private: bool = False, lang: str = "en",
             wiki_base: str | None = None, brave_base: str | None = None, pages: int = 2) -> dict:
    """Gathers sources for a question. Returns sources with excerpts and any errors. Never invents a source."""
    sources, errors, seen = [], [], set()
    try:
        hits = wikipedia_search(query, lang=lang, base=wiki_base, allow_private=allow_private)
        if hits:
            ext = wikipedia_extract(hits[0]["title"], lang=lang, base=wiki_base, allow_private=allow_private)
            if ext["text"]:
                sources.append({"origin": "Wikipedia", "title": ext["title"], "url": ext["url"], "excerpt": ext["text"][:1200]})
                seen.add(ext["url"])
    except Exception as err:
        errors.append(f"Wikipedia: {err}")
    if brave_key:
        try:
            for hit in brave_search(query, brave_key, base=brave_base, allow_private=allow_private)[:pages]:
                if hit["url"] in seen:
                    continue
                seen.add(hit["url"])
                try:
                    page = fetch_page(hit["url"], allow_private=allow_private)
                    excerpt = page["text"][:1200] or hit["snippet"]
                except Exception as err:
                    errors.append(f"{hit['url']}: {err}")
                    excerpt = hit["snippet"]
                if excerpt:
                    sources.append({"origin": "Web", "title": hit["title"] or page.get("title", ""),
                                    "url": hit["url"], "excerpt": excerpt})
        except Exception as err:
            errors.append(f"Brave Search: {err}")
    return {"query": query, "sources": sources, "errors": errors}


def format_research(result: dict) -> str:
    if not result["sources"]:
        reason = "; ".join(result["errors"]) or "no sources were found"
        return f"I couldn't gather sources for '{result['query']}': {reason}."
    lines = [f"Sources for '{result['query']}':"]
    for i, s in enumerate(result["sources"], 1):
        lines.append(f"[{i}] {s['title']} ({s['origin']}): {s['excerpt'][:400]} {s['url']}")
    if len(result["sources"]) > 1:
        lines.append("Several sources were read; check the links if they disagree.")
    if result["errors"]:
        lines.append("Some sources could not be read: " + "; ".join(result["errors"]))
    return "\n".join(lines)
