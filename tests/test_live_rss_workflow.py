from pathlib import Path
import textwrap

import yaml


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "live-rss-smoke-test.yml"


def _discovery_script():
    workflow = yaml.load(WORKFLOW.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
    steps = workflow["jobs"]["live-feed-discovery"]["steps"]
    step = next(item for item in steps if item.get("name") == "Fetch live RSS and validate the result")
    lines = step["run"].splitlines()
    assert lines[0].strip() == "python - <<'PY'"
    assert lines[-1].strip() == "PY"
    return textwrap.dedent("\n".join(lines[1:-1]))


def test_live_discovery_inline_python_compiles():
    compile(_discovery_script(), str(WORKFLOW), "exec")


def test_live_discovery_uses_reusable_acquisition_service_and_failure_types():
    script = _discovery_script()
    assert "from acp.sources.acquisition import acquire_candidate" in script
    assert "from acp.sources.http_fetcher import HTTPFetchError, SafeHTTPFetcher" in script
    assert "acquire_candidate(candidate, feed_config, fetcher)" in script
    assert "article_result.get(\"errors\")" in script
    assert "article_errors" not in script


def test_live_discovery_does_not_print_full_feed_json_or_publish():
    script = _discovery_script()
    assert "print(result.stdout" not in script
    assert '\"publishing_performed\": False' in script
    assert "No publishing performed" in script
