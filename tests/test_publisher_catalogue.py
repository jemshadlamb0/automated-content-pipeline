import pytest
import yaml

from acp.sources.catalogue import (
    PublisherProfileError,
    list_publisher_profiles,
    load_publisher_profile,
    validate_publisher_profile,
)


def valid_profile():
    return {
        "id": "example-news",
        "name": "Example News RSS",
        "publisher": "Example Publisher",
        "region_tier": "global",
        "source": {
            "adapter": "rss_atom",
            "feed_url": "https://publisher.example/rss.xml",
            "allowed_hosts": ["publisher.example"],
            "article_hosts": ["publisher.example"],
        },
        "retrieval": {
            "prefer_publisher_feed_content": True,
            "article_page_fallback": "bounded_https",
            "on_access_restriction": "metadata_only",
        },
        "rights": {
            "noncommercial_ai_processing": "unreviewed",
            "commercial_ai_processing": "unreviewed",
            "verbatim_republication": "unreviewed",
            "attribution_required": True,
            "review_note": "Terms not yet reviewed.",
        },
    }


def test_default_catalogue_has_openai_news_with_unreviewed_rights():
    profile = load_publisher_profile("openai-news")
    assert profile["source"]["adapter"] == "rss_atom"
    assert profile["rights"]["commercial_ai_processing"] == "unreviewed"
    assert profile["retrieval"]["on_access_restriction"] == "metadata_only"


def test_catalogue_listing_excludes_markdown_template():
    profiles = list_publisher_profiles()
    assert [item["id"] for item in profiles] == ["openai-news"]


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda p: p.update({"id": "../unsafe"}), "profile id"),
        (lambda p: p["source"].update({"feed_url": "http://publisher.example/rss.xml"}), "HTTPS"),
        (lambda p: p["retrieval"].update({"on_access_restriction": "retry_with_browser"}), "metadata_only"),
        (lambda p: p["rights"].update({"commercial_ai_processing": "approved"}), "reviewed_by"),
        (lambda p: p["rights"].update({"attribution_required": False}), "attribution_required"),
    ],
)
def test_profile_validation_rejects_unsafe_or_unreviewed_policy_changes(mutate, message):
    profile = valid_profile()
    mutate(profile)
    if message is None:
        # "approved" is a valid state value; it still requires a human terms review.
        assert validate_publisher_profile(profile)["rights"]["commercial_ai_processing"] == "approved"
    else:
        with pytest.raises(PublisherProfileError, match=message):
            validate_publisher_profile(profile)


def test_load_profile_rejects_path_traversal(tmp_path):
    with pytest.raises(PublisherProfileError, match="Invalid publisher profile"):
        load_publisher_profile("../outside", tmp_path)


def test_load_profile_checks_profile_id_matches_filename(tmp_path):
    publishers = tmp_path / "publishers"
    publishers.mkdir()
    (publishers / "example-news.yaml").write_text(
        yaml.safe_dump({**valid_profile(), "id": "different-id"}),
        encoding="utf-8",
    )
    with pytest.raises(PublisherProfileError, match="ID mismatch"):
        load_publisher_profile("example-news", tmp_path)



def test_approved_rights_require_review_record_and_terms_url():
    profile = valid_profile()
    profile["rights"].update({
        "commercial_ai_processing": "approved",
        "reviewed_by": "Legal review",
        "reviewed_on": "2026-10-18",
        "terms_url": "https://publisher.example/terms",
    })
    assert validate_publisher_profile(profile)["rights"]["commercial_ai_processing"] == "approved"
