# Publisher profile template

Create a new YAML file named \`<publisher-id>.yaml\` in this directory. Start from this shape:

\`\`\`yaml
id: example-publisher
name: Example Publisher News Feed
publisher: Example Publisher
region_tier: global
homepage: https://publisher.example/
source:
  adapter: rss_atom
  feed_url: https://publisher.example/rss.xml
  allowed_hosts:
    - publisher.example
  article_hosts:
    - publisher.example
retrieval:
  prefer_publisher_feed_content: true
  article_page_fallback: bounded_https
  on_access_restriction: metadata_only
rights:
  noncommercial_ai_processing: unreviewed
  commercial_ai_processing: unreviewed
  verbatim_republication: unreviewed
  attribution_required: true
  review_note: "Record the source of the terms review and any written permission."
\`\`\`

Supported adapters are \`rss_atom\`, \`json_api\`, and \`licensed_feed\`. The latter two are catalogue declarations until their specific documented API/feed adapters are implemented.

Rights states must be one of \`approved\`, \`unreviewed\`, or \`prohibited\`. Never use \`approved\` without a recorded terms/licence review. A profile documents the source's known mechanics and review state; it does not create legal permission.

On HTTP 401/403, paywall, legal restriction, or applicable rate limit, the retrieval policy is metadata-only. Do not spoof browsers, rotate proxies, reuse session cookies, or probe undocumented endpoints.
