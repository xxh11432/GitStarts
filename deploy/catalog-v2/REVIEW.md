# Local review · 2026-12-25

Status **pending product review**. The authenticated GitHub crawl ran on the development machine. No production overlap was requested, no import of this bundle was performed, and no production services were contacted. The compact reports are in [out/audit_report.md](out/audit_report.md) and [out/audit_report.json](out/audit_report.json). The local JSONL and replay evidence remain in this worktree under out/.

| Stratum | Rows | Example from the 20 reviewed descriptions | Review finding |
|---|---:|---|---|
| Agent | 850 | gomate-community/TrustRAG | Confirm the primary track for tools such as spider-rs/spider that supply data to agents. |
| Backend | 750 | hantsy/nestjs-rest-sample | The sample includes libraries and plugins as well as complete servers. |
| Full stack | 800 | docusealco/docuseal | Check for a server component in itsnitinr/vscode-portfolio and factory-js/factory-js. |
| Skill | 400 | microsoft/playwright-mcp | Check whether projects bundling skills, such as zhouxiaoka/autoclip, are useful primarily as skills. |
| Trending | 200 | githubnext/pdd-kit | All 232 hot candidates, including 32 overlaps, use cold-start estimates. |

The review covered 100 sampled metadata rows. It did not build projects or certify the human mislabel threshold. Earlier passes exposed framework-only matches, incidental MCP clients and nontechnical utilities. Discovery now includes description searches, full-stack evidence checks, stronger MCP checks and 15 named review exclusions. A further pass could inspect nested skill directories and paired web and API entry points. See the runbook for manual acceptance and the remaining API and snapshot checks.

An isolated MySQL 8.0.46 fixture rehearsal used 3,000 approved test rows. Repeated initialization and expansion succeeded. Cutover retained the overlapping ID. Rollback restored all three original rows with zero field differences. Cleanup refused early execution and missing language backfill, preserved the favorited associations, removed only the unfavorited associations and allowed distinct language and topic Java tags after the index change.
