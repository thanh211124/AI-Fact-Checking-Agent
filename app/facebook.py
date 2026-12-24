"""Read public post text in a disposable, signed-out browser context."""

import re
from threading import BoundedSemaphore
from urllib.parse import parse_qs, urlencode, urlsplit

from playwright.sync_api import Error, TimeoutError, sync_playwright

from .providers import Providers, VerificationError


HOSTS = {"facebook.com", "www.facebook.com", "m.facebook.com"}
POST = re.compile(r"/(?:groups/)?[\w.-]+/posts/(?:[^/]+/)?(\d+|pfbid[A-Za-z0-9]+)/?")
SHARE = re.compile(r"/share/p/[A-Za-z0-9_-]+/?")
SLOTS = BoundedSemaphore(2)
MESSAGE = '[role="main"] [role="article"] [data-ad-preview="message"]'


def post_target(url: str) -> tuple[str, str | None] | None:
    """Only navigate to known Facebook post routes, dropping tracking parameters."""
    parts = urlsplit(url)
    if (parts.scheme not in {"https", "http"} or parts.hostname not in HOSTS
            or parts.username is not None or parts.port is not None):
        return None
    base = "https://www.facebook.com" + parts.path
    match = POST.fullmatch(parts.path)
    if match:
        return base, match[1]
    if SHARE.fullmatch(parts.path):
        return base, None
    if parts.path in {"/story.php", "/permalink.php"}:
        query = parse_qs(parts.query)
        post_id = query.get("story_fbid", [""])[0]
        owner = query.get("id", [""])[0]
        if re.fullmatch(r"\d+|pfbid[A-Za-z0-9]+", post_id) and owner.isdigit():
            return base + "?" + urlencode({"story_fbid": post_id, "id": owner}), post_id
    return None


def allow_resource(route):
    request = route.request
    url = urlsplit(request.url)
    host = url.hostname or ""
    allowed = host in HOSTS or host.endswith((".fbcdn.net", ".facebook.com"))
    if (url.scheme != "https" or url.port is not None or not allowed
            or request.resource_type in {"image", "media", "font"}
            or (request.is_navigation_request() and host not in HOSTS)):
        route.abort()
    else:
        route.continue_()


def post_text(page):
    # Other messages on the same page can be separate posts or comments.
    messages = page.locator(MESSAGE)
    messages.first.wait_for(state="visible", timeout=7000)
    candidates = messages.evaluate_all("""nodes => nodes.filter(node => {
      const article = node.closest('[role="article"]');
      return node.getClientRects().length && !article.parentElement.closest('[role="article"]')
        && !node.closest('[role="dialog"], [aria-label="Recent posts"], [role="complementary"]')
        && !/^(comment|reply) by /i.test(article.getAttribute('aria-label') || '');
    }).map(node => node.innerText.trim())""")
    if len(candidates) != 1 or not candidates[0]:
        raise VerificationError("Không xác định được bài chính trên Facebook. Hãy dán nội dung bên dưới.")
    text = candidates[0]
    if re.search(r"(?:see more|xem thêm)\s*$", text, re.I):
        raise VerificationError("Facebook chỉ hiển thị một phần bài viết. Hãy dán toàn văn bên dưới.")
    return text


def read_post(target: tuple[str, str | None], providers: Providers) -> str:
    url, post_id = target
    providers.stage = "Playwright · Đọc URL Facebook"
    with providers.run.trace(providers.stage) as span:
        if not SLOTS.acquire(timeout=3):
            raise VerificationError("Trình duyệt đang bận. Hãy thử lại sau.")
        try:
            with sync_playwright() as pw:
                try:
                    browser = pw.chromium.launch(channel="chrome", chromium_sandbox=True, timeout=10000)
                except Error:
                    browser = pw.chromium.launch(chromium_sandbox=True, timeout=10000)
                try:
                    context = browser.new_context(locale="en-US", service_workers="block",
                                                  accept_downloads=False)
                    context.route("**/*", allow_resource)
                    page = context.new_page()
                    response = page.goto(url, wait_until="domcontentloaded", timeout=20000)
                    span.http_status = response.status if response else None
                    actual = post_target(page.url)
                    if (not response or not response.ok or not actual or not actual[1]
                            or (post_id and post_id != actual[1])):
                        raise VerificationError("Facebook không hiển thị đúng bài công khai. "
                                                "Hãy dán nội dung bên dưới.")
                    text = post_text(page)
                    if post_target(page.url) != actual:
                        raise VerificationError("Facebook đã chuyển trang khi đọc bài viết.")
                    return text
                finally:
                    browser.close()
        except TimeoutError:
            raise VerificationError("Không thấy nội dung bài Facebook công khai trong thời gian chờ. "
                                    "Hãy dán nội dung bên dưới.") from None
        except (Error, OSError):
            raise VerificationError("Không mở được bài Facebook. Kiểm tra Chrome hoặc cài Chromium "
                                    "cho Playwright rồi thử lại.") from None
        finally:
            SLOTS.release()
