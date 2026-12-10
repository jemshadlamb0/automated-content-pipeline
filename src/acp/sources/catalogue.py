"""Load a reviewed, explicit catalogue of publisher acquisition profiles."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml


class PublisherProfileError(ValueError):
    """Raised when a publisher profile is missing or unsafe."""


_PROFILE_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
_ADAPTERS = frozenset({"rss_atom", "json_api", "licensed_feed"})
_REVIEW_STATES = frozenset({"approved", "unreviewed", "prohibited"})


def _https_url(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 4096:
        raise PublisherProfileError(f"{label} must be a non-empty HTTPS URL")
    if any(ord(char) < 0x20 or char.isspace() for char in value) or "\\" in value:
        raise PublisherProfileError(f"{label} contains whitespace, control characters or backslashes")
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError as exc:
        raise PublisherProfileError(f"{label} is malformed") from exc
    if (
        parsed.scheme.lower() != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.fragment
        or port not in (None, 443)
    ):
        raise PublisherProfileError(f"{label} must be HTTPS on the standard port without credentials or fragments")
    authority = value.split("://", 1)[1].split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    if "%" in authority:
        raise PublisherProfileError(f"{label} must not percent-encode the authority")
    return value


def validate_publisher_profile(profile: dict[str, Any]) -> dict[str, Any]:
    """Validate publisher mechanics and rights-review state; approval is never inferred."""
    if not isinstance(profile, dict):
        raise PublisherProfileError("Publisher profile must be a YAML mapping")
    profile_id = profile.get("id")
    if not isinstance(profile_id, str) or not _PROFILE_ID.fullmatch(profile_id):
        raise PublisherProfileError("Publisher profile id must be lowercase letters, digits and hyphens")
    for key in ("name", "publisher", "region_tier"):
        value = profile.get(key)
        if not isinstance(value, str) or not value.strip() or len(value) > 200:
            raise PublisherProfileError(f"Publisher profile {key} must be non-empty text up to 200 characters")
    if profile["region_tier"] not in {"local", "national", "global"}:
        raise PublisherProfileError("Publisher profile region_tier must be local, national or global")

    source = profile.get("source")
    if not isinstance(source, dict):
        raise PublisherProfileError("Publisher profile source must be a mapping")
    adapter = source.get("adapter")
    if adapter not in _ADAPTERS:
        raise PublisherProfileError(f"source.adapter must be one of: {', '.join(sorted(_ADAPTERS))}")
    if adapter == "rss_atom":
        _https_url(source.get("feed_url"), "source.feed_url")

    allowed_hosts = source.get("allowed_hosts")
    if (
        not isinstance(allowed_hosts, list)
        or not allowed_hosts
        or len(allowed_hosts) > 50
        or any(
            not isinstance(host, str)
            or not host.strip()
            or len(host) > 253
            or "/" in host
            or ":" in host
            or "@" in host
            or " " in host
            for host in allowed_hosts
        )
    ):
        raise PublisherProfileError("source.allowed_hosts must contain 1–50 hostname patterns")

    retrieval = profile.get("retrieval")
    if not isinstance(retrieval, dict):
        raise PublisherProfileError("Publisher profile retrieval must be a mapping")
    if retrieval.get("prefer_publisher_feed_content") is not True:
        raise PublisherProfileError("retrieval.prefer_publisher_feed_content must be true")
    if retrieval.get("on_access_restriction") != "metadata_only":
        raise PublisherProfileError("retrieval.on_access_restriction must be metadata_only")

    rights = profile.get("rights")
    if not isinstance(rights, dict):
        raise PublisherProfileError("Publisher profile rights must be a mapping")
    for key in ("noncommercial_ai_processing", "commercial_ai_processing", "verbatim_republication"):
        if rights.get(key) not in _REVIEW_STATES:
            raise PublisherProfileError(f"rights.{key} must be approved, unreviewed or prohibited")
    if rights.get("attribution_required") is not True:
        raise PublisherProfileError("rights.attribution_required must remain true")
    if rights.get("review_note") is not None and (
        not isinstance(rights["review_note"], str) or len(rights["review_note"]) > 1000
    ):
        raise PublisherProfileError("rights.review_note must be text up to 1000 characters")
    if any(rights.get(key) == "approved" for key in (
        "noncommercial_ai_processing", "commercial_ai_processing", "verbatim_republication"
    )):
        reviewer = rights.get("reviewed_by")
        reviewed_on = rights.get("reviewed_on")
        terms_url = rights.get("terms_url")
        if not isinstance(reviewer, str) or not reviewer.strip() or len(reviewer) > 200:
            raise PublisherProfileError("approved rights require rights.reviewed_by")
        if not isinstance(reviewed_on, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", reviewed_on):
            raise PublisherProfileError("approved rights require rights.reviewed_on in YYYY-MM-DD format")
        _https_url(terms_url, "rights.terms_url")
    return profile


class PublisherRightsError(PublisherProfileError):
    """Raised when source text is not approved for the requested AI-processing use."""


def require_ai_processing_permission(profile: dict[str, Any], *, commercial: bool) -> None:
    """Fail closed before sending publisher text to an AI model.

    Retrieval may still keep metadata when rights are unreviewed. Any downstream
    generation or model-based analysis must call this guard first.
    """
    validate_publisher_profile(profile)
    right = "commercial_ai_processing" if commercial else "noncommercial_ai_processing"
    state = profile["rights"][right]
    if state != "approved":
        use = "commercial" if commercial else "noncommercial"
        raise PublisherRightsError(
            f"Publisher profile '{profile['id']}' does not approve {use} AI processing "
            f"(rights.{right}={state}). Keep this candidate metadata-only for model processing."
        )


def load_publisher_profile(profile_id: str, config_dir: str | Path = "config") -> dict[str, Any]:
    """Load a publisher profile by a validated ID; reject path traversal."""
    if not isinstance(profile_id, str) or not _PROFILE_ID.fullmatch(profile_id):
        raise PublisherProfileError("Invalid publisher profile identifier")
    path = Path(config_dir) / "publishers" / f"{profile_id}.yaml"
    try:
        with path.open("r", encoding="utf-8") as handle:
            profile = yaml.safe_load(handle)
    except FileNotFoundError as exc:
        raise PublisherProfileError(f"Publisher profile not found: {profile_id}") from exc
    except yaml.YAMLError as exc:
        raise PublisherProfileError(f"Invalid YAML in publisher profile {profile_id}: {exc}") from exc
    if not isinstance(profile, dict) or profile.get("id") != profile_id:
        raise PublisherProfileError(f"Publisher profile ID mismatch: {profile_id}")
    return validate_publisher_profile(profile)


def list_publisher_profiles(config_dir: str | Path = "config") -> list[dict[str, Any]]:
    """List and validate at most 100 YAML publisher profiles."""
    directory = Path(config_dir) / "publishers"
    if not directory.exists():
        return []
    paths = sorted(directory.glob("*.yaml"))
    if len(paths) > 100:
        raise PublisherProfileError("At most 100 publisher profiles are supported")
    profiles = []
    for path in paths:
        profile_id = path.stem
        profile = load_publisher_profile(profile_id, config_dir)
        profiles.append({
            "id": profile["id"],
            "name": profile["name"],
            "publisher": profile["publisher"],
            "adapter": profile["source"]["adapter"],
            "region_tier": profile["region_tier"],
            "commercial_ai_processing": profile["rights"]["commercial_ai_processing"],
        })
    return profiles
