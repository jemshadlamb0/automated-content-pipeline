import pytest

from acp.sources.acquisition import acquire_candidate
from acp.sources.http_fetcher import FetchResponse, HTTPFetchError


HTML_ARTICLE = """<!doctype html>
<html><head>
<meta property="og:title" content="Publisher page headline">
<meta property="article:published_time" content="2026-10-18T09:00:00Z">
<meta property="og:description" content="A page description">
</head><body><main><article>
<p>The publisher reports a detailed development with verified information and clear context for readers.</p>
<p>A second paragraph provides additional details and explains the scope of the reported development.</p>
</article></main></body></html>"""


class FakeFetcher:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.calls = []

    def fetch(self, url, *, allowed_hosts=None, allowed_content_types=None):
        self.calls.append((url, allowed_hosts, allowed_content_types))
        if self.error:
            raise self.error
        return self.response


def candidate(**overrides):
    data = {
        "title": "Feed headline",
        "url": "https://publisher.example/story",
        "summary": "A publisher-provided short teaser.",
        "published_at": "2026-10-18T08:00:00Z",
        "feed_name": "Trusted example feed",
        "publisher_name": "Example Publisher",
        "feed_content": "",
        "feed_content_type": "text/plain",
    }
    data.update(overrides)
    return data


def feed_config():
    return {
        "name": "Trusted example feed",
        "allowed_hosts": ["publisher.example"],
    }


def page_response():
    return FetchResponse(
        url="https://publisher.example/story",
        status=200,
        headers={"content-type": "text/html"},
        body=HTML_ARTICLE.encode(),
        content_type="text/html",
        redirect_hosts=(),
    )


def test_prefers_publisher_provided_html_feed_content_without_http_fetch():
    html = (
        "<article><p>The publisher supplied a complete article body with enough factual "
        "detail to support an original news summary and editorial context.</p></article>"
    )
    fetcher = FakeFetcher(error=HTTPFetchError("must not be called"))
    result = acquire_candidate(
        candidate(feed_content=html, feed_content_type="text/html"),
        feed_config(),
        fetcher,
    )
    assert result.status == "full_text"
    assert result.retrieval_method == "publisher_feed_content"
    assert result.source_name == "Example Publisher"
    assert result.text_characters >= 80
    assert fetcher.calls == []


def test_prefers_publisher_provided_plain_text_feed_content():
    text = (
        "The publisher feed contains a sufficiently detailed article body. "
        "It explains the event, the organizations involved, the scope and the available context."
    )
    result = acquire_candidate(
        candidate(feed_content=text, feed_content_type="text/plain"),
        feed_config(),
        FakeFetcher(error=HTTPFetchError("must not be called")),
    )
    assert result.status == "full_text"
    assert result.retrieval_method == "publisher_feed_content"
    assert text.split(".")[0] in result.evidence.body_text


def test_fetches_article_page_when_feed_contains_only_a_short_summary():
    fetcher = FakeFetcher(response=page_response())
    result = acquire_candidate(candidate(), feed_config(), fetcher)
    assert result.status == "full_text"
    assert result.retrieval_method == "publisher_article_page"
    assert result.title == "Publisher page headline"
    assert result.published_at == "2026-10-18T09:00:00Z"
    assert fetcher.calls[0][1] == ["publisher.example"]


def test_returns_metadata_only_and_classifies_http_403_without_bypass():
    fetcher = FakeFetcher(error=HTTPFetchError("Upstream returned HTTP 403"))
    result = acquire_candidate(candidate(), feed_config(), fetcher)
    assert result.status == "metadata_only"
    assert result.retrieval_method == "metadata_only"
    assert result.title == "Feed headline"
    assert result.summary == "A publisher-provided short teaser."
    assert result.evidence is None
    assert result.attempts[-1].reason_code == "publisher_access_restricted"
    assert len(fetcher.calls) == 1


def test_classifies_http_429_as_rate_limited():
    result = acquire_candidate(
        candidate(),
        feed_config(),
        FakeFetcher(error=HTTPFetchError("Upstream returned HTTP 429")),
    )
    assert result.status == "metadata_only"
    assert result.attempts[-1].reason_code == "publisher_rate_limited"


def test_default_serialization_does_not_expose_full_article_body():
    html = (
        "<article><p>The publisher supplied a complete article body with enough factual "
        "detail to support an original news summary and editorial context.</p></article>"
    )
    result = acquire_candidate(
        candidate(feed_content=html, feed_content_type="text/html"),
        feed_config(),
        FakeFetcher(),
    )
    default_payload = result.as_dict()
    assert "body_text" not in default_payload["evidence"]
    full_payload = result.as_dict(include_evidence_text=True)
    assert "body_text" in full_payload["evidence"]


def test_rejects_non_mapping_feed_configuration():
    with pytest.raises(ValueError, match="feed_config"):
        acquire_candidate(candidate(), None, FakeFetcher())
