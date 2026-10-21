# QuickPizza run logs

See [run report](../../screenshots/quickpizza-2026-10-20/README.md) for settings and results.

`group-results.json` summarizes all three campaigns. UUID directories contain per-campaign API records and durable k6 logs. Root application logs cover the recorded start/end time window. `.log.gz` files contain sampled QuickPizza stdout/stderr; decompress with `gzip -dc filename.log.gz`. `container-timeline.jsonl` records observed overlapping containers. Private API-key patterns were checked; authorization values are redacted in exported text. No environment dumps were collected.
