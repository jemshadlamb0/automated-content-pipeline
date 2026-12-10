"""Rights-aware acquisition service for publisher-grounded source evidence.

Acquisition is deliberately conservative: use explicitly supplied feed content
first, try a normal allowlisted publisher page second, and otherwise return
metadata-only. HTTP access restrictions are recorded, never circumvented.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any

from acp.sources.article import (
    ArticleEvidence,
    ArticleExtractionError,
    extract_article,
    extract_plain_feed_content,
)
from acp.sources.http_fetcher import HTTPFetchError, SafeHTTPFetcher
from acp.security.url_policy import UnsafeURLError


@dataclass(frozen=True)
class AcquisitionAttempt:
    method: str
    outcome: str
    reason_code: str | None = None
    reason: str | None = None


@dataclass(frozen=True)
class AcquisitionResult:
    status: str
    retrieval_method: str
    source_name: str
    source_url: str
    title: str
    published_at: str | None
    summary: str
    text_characters: int
    evidence: ArticleEvidence | None
    attempts: tuple[AcquisitionAttempt, ...]

    def as_dict(self, *, include_evidence_text: bool = False) -> dict[str, Any]:
        result = {
            "status": self.status,
            "retrieval_method": self.retrieval_method,
            "source_name": self.source_name,
            "source_url": self.source_url,
            "title": self.title,
            "published_at": self.published_at,
            "summary": self.summary,
            "text_characters": self.text_characters,
            "attempts": [asdict(item) for item in self.attempts],
        }
        if self.evidence is not None:
            evidence = asdict(self.evidence)
            if not include_evidence_text:
                evidence.pop("body_text", None)
            result["evidence"] = evidence
        return result


def _read(candidate: Any, key: str, default: Any = None) -> Any:
    if isinstance(candidate, dict):
        return candidate.get(key, default)
    return getattr(candidate, key, default)


def _failure_code(exc: Exception) -> str:
    message = str(exc)
    status = re.search(r"\bHTTP\s+(\d{3})\b", message, re.IGNORECASE)
    if status:
        code = int(status.group(1))
        if code in {401, 403, 407}:
            return "publisher_access_restricted"
        if code == 404 or code == 410:
            return "publisher_article_unavailable"
        if code == 429:
            return "publisher_rate_limited"
        if code in {451}:
            return "publisher_legal_restriction"
        return f"upstream_http_{code}"
    if isinstance(exc, UnsafeURLError):
        return "url_policy_rejected"
    if isinstance(exc, ArticleExtractionError):
        return "insufficient_article_evidence"
    if isinstance(exc, HTTPFetchError):
        return "publisher_fetch_failed"
    return "source_processing_failed"


def _attempt(method: str, outcome: str, exc: Exception | None = None) -> AcquisitionAttempt:
    if exc is None:
        return AcquisitionAttempt(method=method, outcome=outcome)
    reason = re.sub(r"[\r\n\t]", " ", f"{type(exc).__name__}: {exc}")[:300]
    return AcquisitionAttempt(
        method=method,
        outcome=outcome,
        reason_code=_failure_code(exc),
        reason=reason,
    )


def acquire_candidate(
    candidate: Any,
    feed_config: dict[str, Any],
    fetcher: SafeHTTPFetcher,
    *,
    min_body_chars: int = 80,
    max_body_chars: int = 20000,
) -> AcquisitionResult:
    """Acquire evidence using feed body -> allowlisted article -> metadata-only."""
    if not isinstance(feed_config, dict):
        raise ValueError("feed_config must be a mapping")
    source_url = str(_read(candidate, "url", "") or "")
    title = str(_read(candidate, "title", "") or "")[:500]
    summary = str(_read(candidate, "summary", "") or "")[:5000]
    feed_name = str(feed_config.get("name") or "Unknown feed")[:200]
    publisher_name = str(_read(candidate, "publisher_name", "") or feed_name)[:200]
    published_at = _read(candidate, "published_at")
    published_at = str(published_at)[:120] if published_at else None
    feed_content = _read(candidate, "feed_content", "") or ""
    feed_content_type = str(_read(candidate, "feed_content_type", "text/plain") or "text/plain").lower()
    attempts: list[AcquisitionAttempt] = []

    if not source_url:
        raise ValueError("candidate.url is required")

    if isinstance(feed_content, str) and len(feed_content.strip()) >= min_body_chars:
        try:
            if feed_content_type in {"text/html", "application/xhtml+xml"}:
                evidence = extract_article(
                    feed_content,
                    source_url,
                    source_name=publisher_name,
                    fallback_title=title,
                    content_type=feed_content_type,
                    min_body_chars=min_body_chars,
                    max_body_chars=max_body_chars,
                )
            elif feed_content_type == "text/plain":
                evidence = extract_plain_feed_content(
                    feed_content,
                    source_url,
                    source_name=publisher_name,
                    title=title,
                    published_at=published_at,
                    description=summary,
                    min_body_chars=min_body_chars,
                    max_body_chars=max_body_chars,
                )
            else:
                raise ArticleExtractionError("Unsupported publisher-provided feed content type")
            attempts.append(_attempt("publisher_feed_content", "extracted"))
            return AcquisitionResult(
                status="full_text",
                retrieval_method="publisher_feed_content",
                source_name=evidence.source_name,
                source_url=evidence.source_url,
                title=evidence.title,
                published_at=evidence.published_at,
                summary=summary,
                text_characters=len(evidence.body_text),
                evidence=evidence,
                attempts=tuple(attempts),
            )
        except (ArticleExtractionError, ValueError) as exc:
            attempts.append(_attempt("publisher_feed_content", "rejected", exc))

    try:
        response = fetcher.fetch(
            source_url,
            allowed_hosts=feed_config.get("allowed_hosts") or None,
            allowed_content_types={"text/html", "application/xhtml+xml"},
        )
        evidence = extract_article(
            response.text(),
            response.url,
            source_name=publisher_name,
            fallback_title=title,
            content_type=response.content_type,
            min_body_chars=min_body_chars,
            max_body_chars=max_body_chars,
        )
        attempts.append(_attempt("publisher_article_page", "extracted"))
        return AcquisitionResult(
            status="full_text",
            retrieval_method="publisher_article_page",
            source_name=evidence.source_name,
            source_url=evidence.source_url,
            title=evidence.title,
            published_at=evidence.published_at or published_at,
            summary=summary or evidence.description,
            text_characters=len(evidence.body_text),
            evidence=evidence,
            attempts=tuple(attempts),
        )
    except (HTTPFetchError, UnsafeURLError, ArticleExtractionError, ValueError, OSError) as exc:
        attempts.append(_attempt("publisher_article_page", "unavailable", exc))

    return AcquisitionResult(
        status="metadata_only",
        retrieval_method="metadata_only",
        source_name=publisher_name,
        source_url=source_url,
        title=title,
        published_at=published_at,
        summary=summary,
        text_characters=0,
        evidence=None,
        attempts=tuple(attempts),
    )
