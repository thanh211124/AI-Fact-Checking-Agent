import re
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit

import httpx

from .providers import Providers, VerificationError, usable
from .facebook import post_target, read_post


def translation_source(url: str) -> str | None:
    """Recover the original HTTPS article from a Google Translate proxy link."""
    parsed = urlsplit(url)
    match = re.fullmatch(r"([a-z0-9-]+)\.translate\.goog", parsed.hostname or "")
    if not match or parsed.port is not None or parsed.username is not None:
        return None
    # A doubled hyphen encodes a literal hyphen, a single one separates DNS labels.
    host = re.sub(r"--|-", lambda m: "-" if m[0] == "--" else ".", match[1])
    if not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}", host):
        return None
    # Keep article parameters and their original escaping, only drop translation options.
    query = "&".join(part for part in parsed.query.split("&")
                     if not unquote(part.partition("=")[0]).startswith("_x_tr_"))
    return parsed._replace(scheme="https", netloc=host, query=query, fragment="").geturl()


class WikiText(HTMLParser):
    """Read the article fragment returned by MediaWiki without executing markup."""

    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "nav", "sup", "aside"):
            self.skip += 1
        elif not self.skip and tag in ("p", "br", "li", "h2", "h3", "td"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "nav", "sup", "aside"):
            self.skip = max(0, self.skip - 1)

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def fandom_article(providers, host, title):
    providers.stage = "Fandom · API MediaWiki"
    with providers.run.trace(providers.stage) as span:
        try:
            response = providers.client.get(
                f"https://{host}/api.php",
                params={"action": "parse", "page": title, "prop": "text", "format": "json"},
                timeout=12, follow_redirects=False,
            )
            span.http_status = response.status_code
            page = response.raise_for_status().json()["parse"]
            markup = page["text"]["*"]
            if not isinstance(markup, str) or not page["title"]:
                raise ValueError
            parser = WikiText()
            parser.feed(markup)
            parser.close()
            text = re.sub(r"\s+", " ", "".join(parser.parts)).strip()
            if not text:
                raise ValueError
            return text
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AssertionError):
            raise VerificationError("API Fandom không trả về nội dung bài viết.") from None


def read_url(url: str, providers: Providers) -> tuple[str, str]:
    post = post_target(url)
    if post:
        return read_post(post, providers), "facebook"
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    # Only canonical public articles can be mapped to MediaWiki page titles.
    if (re.fullmatch(r"[a-z0-9-]+\.fandom\.com", host) and parsed.port is None
            and parsed.path.startswith("/wiki/") and parsed.path[6:] and not parsed.query):
        try:
            return fandom_article(providers, host, unquote(parsed.path[6:])), "fandom"
        except VerificationError:
            pass

    target = parsed._replace(fragment="").geturl()
    try:
        pages = providers.tavily("extract", urls=[target])
        return pages[0]["raw_content"], "extract"
    except (VerificationError, httpx.TimeoutException):
        status = providers.run.spans[-1].http_status
        if status in (401, 403, 429, 432):
            raise

    # Do not replace the submitted page with a similar article or a different revision.
    query = unquote(parsed.path.rstrip("/").split("/")[-1]).replace("_", " ").replace("-", " ")
    results = providers.tavily("search", query=(query.strip() or host)[:300],
                               include_domains=[host], include_raw_content=True, max_results=5)
    for item in results:
        if not isinstance(item, dict) or not isinstance(item.get("url"), str):
            continue
        if item["url"].split("#", 1)[0] != target:
            continue
        for key, method in (("raw_content", "indexed"), ("content", "excerpt")):
            if usable(item.get(key)):
                return item[key], method
    raise VerificationError("Hệ thống không đọc được URL và không tìm thấy bản lưu khớp đường dẫn. "
                            "Bạn có thể nhập nội dung ngay bên dưới.")
