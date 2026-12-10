# Publisher source catalogue and adapter model

The catalogue records one publisher integration per YAML profile in `config/publishers/`. A profile records source mechanics and rights-review state; it does **not** grant permission to process, commercialize or republish content.

## Implemented adapter

- `rss_atom`: bounded RSS 2.0 and Atom 1.0 retrieval through the safe HTTP fetcher, including publisher-provided RSS `content:encoded` and Atom `content`.
- The reusable acquisition service prefers publisher-provided feed content, then a bounded HTTPS article-page fetch under the feed host allowlist, then metadata-only.
- Access restrictions are classified (for example, `publisher_access_restricted`, `publisher_rate_limited`, and `publisher_article_unavailable`). The pipeline does not spoof browsers, rotate proxies, use session cookies or probe hidden endpoints.

## Catalogue profile fields

Each profile declares its ID, publisher name, region tier, source adapter, feed URL, host allowlist, retrieval policy and three distinct rights-review states:
- noncommercial AI processing;
- commercial AI processing; and
- verbatim republication.

Each rights state is `approved`, `unreviewed`, or `prohibited`. Any `approved` status requires a reviewer, ISO date and HTTPS terms/permission reference. The initial OpenAI News profile deliberately leaves all rights states `unreviewed`. This is a record of uncertainty, not an implied grant. The function `require_ai_processing_permission(profile, commercial=...)` fails closed unless the relevant AI-processing right is explicitly approved; inference orchestration must call it before sending article text to a model.

The CLI can list validated profiles:

~~~bash
python -m acp.main --list-publishers
~~~

A feed may bind to a profile with `publisher_profile: openai-news`. Configuration validation confirms that the feed URL matches the profile and that the configured host allowlist is covered by the profile allowlist.

## Adapter maturity

| Adapter | Catalogue state | Execution state |
|---|---|---|
| RSS/Atom | Supported | Implemented and tested |
| JSON API | Schema accepted | Not implemented; a documented API-specific adapter is still required |
| Licensed feed | Schema accepted | Not implemented; entitlement, contract and source delivery must be configured |

Do not add a publisher-specific API endpoint based on guesswork. Before implementing a new adapter, verify official documentation, authentication, quotas, attribution and current commercial/AI-use terms. Store credentials only in secrets.

## Adding a publisher

1. Create `config/publishers/<publisher-id>.yaml` from `config/publishers/TEMPLATE.md`.
2. Set source hosts and URL(s) from publisher documentation; use exact minimal host allowlists.
3. Keep all rights states `unreviewed` until there is a documented review. Mark a use approved only with a reviewer, date and terms/permission URL.
4. Add a configured feed with the matching `publisher_profile` ID.
5. Add fixture tests for the publisher's real public feed format and a mocked page-access outcome. Do not make regular CI scrape live publishers.
6. Run CI and the manual/live smoke test. A successful feed fetch does not imply that full article text is available or that model processing is permitted.

## Current coverage and limitations

The only active publisher profile is OpenAI News RSS. No publisher-specific API or paid/licensed content provider is integrated yet. The catalogue is designed to expand by verified publisher, not to claim universal full-text access. The public source repository is not the production content delivery service; job queues, user tenants, inference entitlements and Telegram delivery remain separate roadmap phases.
