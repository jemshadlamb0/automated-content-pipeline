from pathlib import Path

import pytest
import yaml

from acp.sources.catalogue import (
    PublisherProfileError,
    PublisherRightsError,
    list_publisher_profiles,
    load_publisher_profile,
    validate_publisher_profile,
    require_ai_processing_permission,
)
from acp.config import ConfigurationError, load_settings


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



def test_default_settings_references_a_validated_publisher_profile():
    settings_path = Path(__file__).resolve().parents[1] / "config" / "settings.yaml"
    settings = load_settings(settings_path)
    feed = settings["sources"]["feeds"][0]
    assert feed["publisher_profile"] == "openai-news"
    profile = load_publisher_profile(feed["publisher_profile"], settings_path.parent)
    assert profile["source"]["feed_url"] == feed["url"]


def test_settings_reject_feed_url_that_disagrees_with_publisher_profile(tmp_path):
    root = Path(__file__).resolve().parents[1] / "config"
    config_dir = tmp_path / "config"
    (config_dir / "publishers").mkdir(parents=True)
    (config_dir / "publishers" / "openai-news.yaml").write_text(
        (root / "publishers" / "openai-news.yaml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    settings_text = (root / "settings.yaml").read_text(encoding="utf-8")
    settings_text = settings_text.replace(
        "https://openai.com/news/rss.xml",
        "https://openai.com/another-feed.xml",
        1,
    )
    path = config_dir / "settings.yaml"
    path.write_text(settings_text, encoding="utf-8")
    with pytest.raises(ConfigurationError, match="does not match its publisher profile"):
        load_settings(path)



@pytest.mark.parametrize("commercial", [True, False])
def test_model_processing_is_blocked_while_rights_are_unreviewed(commercial):
    with pytest.raises(PublisherRightsError, match="metadata-only"):
        require_ai_processing_permission(valid_profile(), commercial=commercial)


def test_model_processing_is_allowed_only_for_explicitly_approved_scope():
    profile = valid_profile()
    profile["rights"].update({
        "commercial_ai_processing": "approved",
        "noncommercial_ai_processing": "unreviewed",
        "reviewed_by": "Legal review",
        "reviewed_on": "2026-10-18",
        "terms_url": "https://publisher.example/terms",
    })
    require_ai_processing_permission(profile, commercial=True)
    with pytest.raises(PublisherRightsError, match="noncommercial"):
        require_ai_processing_permission(profile, commercial=False)


def test_prohibited_ai_processing_is_never_allowed():
    profile = valid_profile()
    profile["rights"]["commercial_ai_processing"] = "prohibited"
    with pytest.raises(PublisherRightsError, match="prohibited"):
        require_ai_processing_permission(profile, commercial=True)



def test_settings_reject_publisher_profile_feed_with_empty_host_allowlist(tmp_path):
    root = Path(__file__).resolve().parents[1] / "config"
    config_dir = tmp_path / "config"
    (config_dir / "publishers").mkdir(parents=True)
    (config_dir / "publishers" / "openai-news.yaml").write_text(
        (root / "publishers" / "openai-news.yaml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    settings_text = (root / "settings.yaml").read_text(encoding="utf-8")
    settings_text = settings_text.replace(
        "      allowed_hosts:\n        - openai.com\n",
        "      allowed_hosts: []\\n",
        1,
    )
    assert "      allowed_hosts: []" in settings_text
    path = config_dir / "settings.yaml"
    path.write_text(settings_text, encoding="utf-8")
    with pytest.raises(ConfigurationError, match="must be non-empty"):
        load_settings(path)
