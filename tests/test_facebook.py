import pytest
from playwright.sync_api import sync_playwright

from app.facebook import post_target, post_text
from app.providers import VerificationError


@pytest.mark.parametrize("url", [
    "https://facebook.com.example.org/site/posts/123/",
    "https://www.facebook.com:8080/site/posts/123/",
    "https://name@www.facebook.com/site/posts/123/",
    "https://www.facebook.com/login",
    "https://www.facebook.com/redirect.php?url=https://example.com",
    "https://www.facebook.com/site/posts/",
    "https://www.facebook.com/site/posts/../123/../",
])
def test_not_a_supported_post(url):
    assert post_target(url) is None


def test_post_routes():
    assert post_target("https://m.facebook.com/site/posts/title/123/?fbclid=test#comments") == (
        "https://www.facebook.com/site/posts/title/123/", "123")
    assert post_target("https://facebook.com/groups/123/posts/456/")[1] == "456"
    assert post_target("https://www.facebook.com/site/posts/pfbidAbC123")[1] == "pfbidAbC123"
    assert post_target("https://www.facebook.com/share/p/AbC123/")[1] is None
    assert post_target("https://facebook.com/story.php?id=2&story_fbid=123&ref=track") == (
        "https://www.facebook.com/story.php?story_fbid=123&id=2", "123")


def test_post_dom_in_chrome():
    with sync_playwright() as pw:
        from playwright.sync_api import Error
        try:
            browser = pw.chromium.launch(channel="chrome", chromium_sandbox=True)
        except Error:
            try:
                browser = pw.chromium.launch(chromium_sandbox=True)
            except Error:
                pytest.skip("Chrome or Playwright Chromium required for DOM test")
        try:
            page = browser.new_page()
            page.set_content("""
            <main role="main">
              <article role="article">
                <div data-ad-preview="message" id="post">Main post</div>
                <div role="article"><div data-ad-preview="message">Reply</div></div>
              </article>
              <article role="article" aria-label="Comment by Someone">
                <div data-ad-preview="message">Comment</div>
              </article>
              <div aria-label="Recent posts"><article role="article">
                <div data-ad-preview="message">Other post</div>
              </article></div>
            </main>""")
            assert post_text(page) == "Main post"
            page.locator("#post").evaluate("e => e.innerText = 'Truncated… See more'")
            with pytest.raises(VerificationError, match="một phần"):
                post_text(page)
            page.locator("#post").evaluate("e => e.remove()")
            with pytest.raises(VerificationError, match="bài chính"):
                post_text(page)
        finally:
            browser.close()
