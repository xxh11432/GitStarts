# Catalog V2 operations

Phase 2 runs independently on a workstation. Everything else below is an operator procedure for a separately authorized rehearsal or deployment. Use Bash from the repository root except inside the indicated subshells. Set DB, DB_USER, DB_PORT, QDRANT_URL, BASE_URL and BACKUP_DIR in the operator environment. Use loopback endpoints and a restricted MySQL login path named catalog pointing to the same local database. Keep backups outside the checkout. These scripts never contact a GitStars server on their own.

## 0 · Freeze and back up

Use MySQL 8.0.21+ (JSON_VALUE), InnoDB and utf8mb4. Confirm at least 3 GB free disk, more than 150 MB available RAM, stable swap, under 40 database connections and normal error rates. Pause on a breach or any OOM. Watch throughout, including during DDL. Verify a restore on an isolated host before proceeding.

```bash
set -eu
umask 077
free -m
df -h
docker stats --no-stream
mysql --login-path=catalog "$DB" -e "SELECT VERSION(); SHOW STATUS LIKE 'Threads_connected'; SELECT COUNT(*) FROM favorites"
docker compose stop ingest-worker
SYNC_ENABLED=false WORKER_ENABLED=false docker compose up -d --no-deps --wait backend
mysqldump --login-path=catalog --single-transaction --quick --routines --triggers "$DB" > "$BACKUP_DIR/v1.sql"
sha256sum "$BACKUP_DIR/v1.sql" > "$BACKUP_DIR/v1.sha256"
curl -fsS "$QDRANT_URL/collections/repo_chunks" > "$BACKUP_DIR/qdrant-v1.json"
redis-cli --rdb "$BACKUP_DIR/v1.rdb"
mysql --login-path=catalog "$DB" -NB -e "SELECT full_name FROM repositories" > "$BACKUP_DIR/names.txt"
```

Use the installed Redis authentication and configured private endpoint. Keep existing secrets and release settings in the deployment vault. Leave frontend, nginx, Redis, MySQL and the original Qdrant collection running. Freeze sync and ingestion for all subsequent restarts until explicitly enabled.

## 1 · Expand

```bash
mysql --login-path=catalog "$DB" < deploy/catalog-v2/01_expand_schema.sql
mysql --login-path=catalog "$DB" < deploy/catalog-v2/02_backup_v1.sql
mysql --login-path=catalog "$DB" -e "SELECT COUNT(*) FROM repositories_backup_v1; SHOW INDEX FROM tags"
```

Fresh installs run deploy/init.sql, which includes the same expansion. Existing installs can rerun 01. A lock timeout or unsupported instant operation should stop rollout for investigation. Run 02 once before any shadow load. It refuses to replace the snapshot. Keep the full backup and repositories_backup_v1 through the observation period.

## 2 · Collect and review on the local workstation

Use Python 3.10+ and GITHUB_TOKEN, GH_TOKEN or an authenticated GitHub CLI for github.com. No local secrets file is read. The tests and replay require no network. The live crawler uses httpx, public search (one request every 2.45 s), batches of up to 50 GraphQL aliases and four local HTTP threads. Budget 2,000 GraphQL points per hour. It checks root paths, README.md blobs and the README API for alternative file names, and evaluates only the first 8 KiB of text. Cache files may contain complete public responses. Keep out/ private and outside version control.

```bash
(
  cd deploy/catalog-v2
  python -m pip install 'httpx>=0.27,<1'
  python -m unittest
  python -m collector.collect --github
  python -m collector.verify out
  python -m collector.import_stage out/catalog_v2.jsonl --dry-run --shadow
)
```

For baseline overlap, add `--baseline path/to/names.txt` to collection. Rerun with the same UTC date to reuse cached requests. After changing rules, replay locally with the actual evidence date, for example

```bash
(cd deploy/catalog-v2 && python -m collector.collect --input out/candidates.gz --as-of 2026-12-25)
```

Review out/audit_report.md and out/audit_report.json against out/catalog_v2.jsonl. The JSON report records the bundle hash. A shortfall exits nonzero and leaves diagnostic reports. Expand discovery and rerun if necessary. The whitelist influences priority only. Compose alone permits more than 30,000 stars. At 200 stars the 200–500 scoring tier applies. Multiple deployment paths with a CLI are hybrid. Fresh trending searches overlap the learnable and skill pipelines. The 7-day estimate is explicitly marked for young repositories, and older repositories wait for snapshots. No monthly estimate is manufactured.

Inspect 20 per stratum and reject at five or more errors. Confirm zero lists or spam, inspect another 50 skills and spot check 30 compose roots before sign-off. Candidates are heuristic, and a deployment signal does not establish that a project builds. Update rules/exclude_rules.json with reviewed exceptions, then regenerate and review the new hash. Offline D04/D05 checks cover local mappings. The live API, human D03 and measured D07 coverage require separate checks. Keep the bundle offline until signed off.

### Optional Chinese descriptions before import

After review, run from a full checkout with the audited input and report in `deploy/catalog-v2/out`. The translator reuses the worker's JSON and language rules. Dry run needs no credentials and makes no requests. For an authorized translation run, inject `LLM_BASE_URL` (including the API version), `LLM_API_KEY` and `LLM_CHAT_MODEL` into the process environment. Only the description and a numeric row ID go to the model.

```bash
(
  cd deploy/catalog-v2
  python -m collector.translate_descriptions out/catalog_v2.jsonl --dry-run --batch-size 20
  python -m collector.translate_descriptions out/catalog_v2.jsonl --apply --batch-size 20 \
    --output out/catalog_v2.zh.jsonl
  python -m collector.import_stage out/catalog_v2.jsonl --enriched out/catalog_v2.zh.jsonl --dry-run --shadow
)
```

Repeat the same translation command after an interruption. Each successful batch atomically replaces the enriched file. Matching SHA-256 hashes of trimmed UTF-8 source text skip translation. Predominantly Chinese text is copied locally. Inspect translated samples for factual fidelity and technical terms before use. Keep the audited input and report unchanged. To use the enriched copy, add `--enriched out/catalog_v2.zh.jsonl` to the Phase 3 import below. The importer verifies the original audit digest and permits changes only to `description_zh` and `description_zh_hash`. Overlaps keep their V1 description and can take the staged translation early only when its hash matches that source.

## 3 · Stage and align IDs

Deploy the expanded schema first. Enable **backend visibility filtering before any shadow writes**. Verify this applies to every list and search, including BM25. Keep direct detail and favorites accessible. Keep the V1 AI reader on repo_chunks without a required in_catalog payload field until Phase 5. With an approved bundle on the import host, supply MYSQL_PWD via the secret manager. Writes require --apply, a user and a database. The importer only connects to 127.0.0.1.

```bash
CATALOG_FILTER_IN_CATALOG=true CATALOG_ACTIVE_VERSION=1 CATALOG_CACHE_PREFIX=v1 \
  CATALOG_SYNC_MODE=v1 CATALOG_SNAPSHOT_ENABLED=false SYNC_ENABLED=false QDRANT_COLLECTION=repo_chunks \
  docker compose up -d --no-deps --wait backend
(
  cd deploy/catalog-v2
  python -m pip install 'PyMySQL[rsa]>=1.1,<2'
  python -m collector.import_stage out/catalog_v2.jsonl --apply --approved --shadow \
    --user "$DB_USER" --database "$DB" --port "$DB_PORT" --batch-size 50 --sleep-ms 200
)
mysql --login-path=catalog "$DB" -e "SELECT pool_type,track,COUNT(*) FROM repo_catalog_stage WHERE audit_status='approved' GROUP BY pool_type,track; SELECT status FROM catalog_batches WHERE catalog_version=2"
```

One importer at a time. To stage pending review only, omit --approved and --shadow. Retry a partial staging batch using the same file and settings. Resolve stale names before reloading a different bundle. Approved overlaps receive catalog_version=2 and V2 indexing metadata while keeping their existing IDs, visibility and V1 descriptive fields. New V2 rows have in_catalog=0. Confirm shadow_loaded and exactly 3,000 approved V2 IDs before indexing.

## 4 · Prepare vectors

Create the collection only if absent. Scope both overrides below to the isolated ingest-worker command. Leave live readers on repo_chunks. The worker sends targetCatalogVersion=2 to both internal paging endpoints and indexes matching rows with in_catalog=true in repo_chunks_v2 regardless of current SQL visibility. Missing or different versions are rejected. The worker shares the document store with V1, so keep the backup and the normal worker stopped.

```bash
curl -fsS -X PUT "$QDRANT_URL/collections/repo_chunks_v2" -H 'Content-Type: application/json' \
  -d '{"vectors":{"size":1024,"distance":"Cosine","on_disk":true},"quantization_config":{"scalar":{"type":"int8","always_ram":false}}}'
CATALOG_INDEX_TARGET_VERSION=2 QDRANT_COLLECTION=repo_chunks_v2 CATALOG_SUMMARY_ONLY_POOLS=trending \
  INDEX_FULL_REBUILD=true INDEX_ON_STARTUP=true INDEX_MAX_REPOS=0 INDEX_INTERVAL_MINUTES=0 \
  SUMMARY_BACKFILL_RPS=0.6 WORKER_ENABLED=true \
  docker compose up -d --no-deps ingest-worker
docker stats --no-stream
curl -fsS "$QDRANT_URL/collections/repo_chunks_v2"
```

Use bge-m3, batch 16, 192 MB worker limit, on-disk Qdrant under 160 MB, INT8 with rescoring. Write summary chunks only for trending. Check the leading 100 from each track and skill first. Require at least 2,850 distinct approved repository IDs in the new collection, verified by scrolling payload IDs against stage. Check both overlaps and new IDs, zero foreign IDs, catalog_version=2 and in_catalog=true. A point count alone is insufficient. Stop for 429 backoff, resource pressure or frontend 5xx ≥0.5%.

### Optional worker backfill during Phase 4

Translation defaults to off. To fill missing or changed descriptions during the isolated build, add the following overrides to the Phase 4 worker invocation, or use this command in its place. Leave the live readers untouched. The worker processes trending and unchanged README rows too. It starts at most one description batch per second. Allow for other model calls on the same account and monitor for rate limiting.

```bash
DESCRIPTION_TRANSLATE_ENABLED=true DESCRIPTION_TRANSLATE_BATCH_SIZE=20 \
  CATALOG_INDEX_TARGET_VERSION=2 QDRANT_COLLECTION=repo_chunks_v2 CATALOG_SUMMARY_ONLY_POOLS=trending \
  INDEX_FULL_REBUILD=true INDEX_ON_STARTUP=true INDEX_MAX_REPOS=0 INDEX_INTERVAL_MINUTES=0 \
  SUMMARY_BACKFILL_RPS=0.6 WORKER_ENABLED=true docker compose up -d --no-deps ingest-worker
```

## 5 · Switch or roll back

Schedule low traffic. Verify a shadow_loaded batch, backup, approved counts, tag backfill plan, Qdrant coverage and release environment passthrough. Pause the worker. SQL refuses an incomplete batch, preserves IDs and writes visibility and batch state in one transaction. External services switch separately. Rebuild tag associations using the compatible backend, retaining V1 associations or their backup. The single-column slug constraint prevents duplicate namespaces until Phase 6.

```bash
docker compose stop ingest-worker
mysql --login-path=catalog "$DB" < deploy/catalog-v2/03_cutover_v2.sql
export CATALOG_FILTER_IN_CATALOG=true CATALOG_CACHE_PREFIX=v2 QDRANT_COLLECTION=repo_chunks_v2
export CATALOG_INDEX_TARGET_VERSION= CATALOG_ACTIVE_VERSION=2 CATALOG_SYNC_MODE=v2
export CATALOG_SNAPSHOT_ENABLED=true MATCH_CACHE_VERSION=v8 SYNC_ENABLED=false WORKER_ENABLED=false
docker compose up -d --no-deps --wait backend
docker compose up -d --no-deps --wait llm-service
curl -fsS "$BASE_URL/api/health"
curl -fsS "$BASE_URL/ai/health"
curl -fsS "$BASE_URL/api/meta"
curl -fsS "$BASE_URL/api/repos/rank?type=total"
```

Restart clears process-local BM25. Verify the new index and cache namespace. Once probes pass, recreate the normal worker with `WORKER_ENABLED=true docker compose up -d --no-deps ingest-worker` using the Phase 5 exports. Keep CATALOG_INDEX_TARGET_VERSION empty for normal operation so removals delete points. On failed health, wrong visibility or 5xx over 1%, immediately restore while the rollback window is open. Do not rerun cutover over an active batch.

Cutover prefers a valid staged translation and retains a matching worker translation otherwise. A changed source falls back to the original until translated. To backfill after cutover or keep future syncs translated, use this normal worker invocation after successful probes. Leave the Phase 5 exports in effect. Failed batches keep their old hashes and retry on the next pass. BM25 refreshes within five minutes and cached detail responses can take an hour to expire.

```bash
DESCRIPTION_TRANSLATE_ENABLED=true DESCRIPTION_TRANSLATE_BATCH_SIZE=20 \
  CATALOG_INDEX_TARGET_VERSION= QDRANT_COLLECTION=repo_chunks_v2 INDEX_ON_STARTUP=true \
  WORKER_ENABLED=true docker compose up -d --no-deps ingest-worker
mysql --login-path=catalog "$DB" -e "SELECT COUNT(*) AS pending_zh FROM repositories WHERE in_catalog=1 AND NULLIF(TRIM(description),'') IS NOT NULL AND (NULLIF(TRIM(description_zh),'') IS NULL OR description_zh_hash IS NULL OR description_zh_hash<>SHA2(REGEXP_REPLACE(description,'^[[:space:]]+|[[:space:]]+$',''),256))"
```

For rollback, stop the worker and restore the V1 snapshot. Older snapshots without translation columns restore the original descriptions with the new fields empty.

```bash
docker compose stop ingest-worker
mysql --login-path=catalog "$DB" < deploy/catalog-v2/04_rollback_v1.sql
export QDRANT_COLLECTION=repo_chunks CATALOG_CACHE_PREFIX=v1 MATCH_CACHE_VERSION=v7
export CATALOG_INDEX_TARGET_VERSION= CATALOG_ACTIVE_VERSION=1 CATALOG_SNAPSHOT_ENABLED=false
export SYNC_ENABLED=false WORKER_ENABLED=false CATALOG_SYNC_MODE=v1 CATALOG_FILTER_IN_CATALOG=true
docker compose up -d --no-deps --wait backend
CATALOG_FILTER_IN_CATALOG=false docker compose up -d --no-deps --wait llm-service
curl -fsS "$BASE_URL/api/meta"
curl -fsS "$BASE_URL/api/repos/rank?type=total"
curl -fsS "$BASE_URL/ai/health"
```

Rollback restores every repository field from the snapshot and hides pure-new rows. Preserve the visibility filter. If a separate tag or document job changed V1 associations, restore its own backup as well. Rehearse within two minutes.

## 6 · Observe and retire

Check 3,000 active IDs, no missing favorites, 10 pages without repeats, legacy links and Android detail/favorite edits, API slugs and topic aliases, weekly ≤20 and monthly ≤30, estimated vs pending labels and ≥95% snapshot coverage on day 7. Verify 20 AI queries with ≥85% relevant top-five hits, no hidden results or stale cache, and healthy RAM, swap, error rate and container restarts. Retain both V1 backups for seven full days.

```bash
mysql --login-path=catalog "$DB" -e "SELECT pool_type,track,COUNT(*) FROM repositories WHERE in_catalog=1 GROUP BY pool_type,track; SELECT COUNT(*) FROM favorites f LEFT JOIN repositories r ON r.id=f.repo_id WHERE r.id IS NULL; SELECT name,slug FROM tags WHERE type='language' AND name IN ('C','C++','C#'); SELECT cutover_at,status FROM catalog_batches WHERE catalog_version=2"
mysql --login-path=catalog "$DB" < deploy/catalog-v2/05_cleanup_after_7d.sql
mysql --login-path=catalog "$DB" -e "SHOW INDEX FROM tags"
SYNC_ENABLED=true CATALOG_SYNC_MODE=v2 docker compose up -d --no-deps --wait backend
```

05 checks active batch age, composite uniqueness and c/cpp/csharp backfill. It removes only redundant associations and documents for offline V1 rows without favorites. Repository rows remain for direct links. Index removal uses a separate online DDL operation after commit. Reconcile language Java and topic java after removing the old index. Retire repo_chunks and the offline backup only by a separate reviewed operation after rollback is closed. Persist the approved service configuration in deployment management.

## 前沿高星补录

在本目录执行 `python -m collector.import_frontier out/frontier_breakout_100.zh.jsonl --dry-run`，
将标准输出接入 MySQL 批处理客户端（禁用 `--force`）。仅使用会话临时表检查 100 条已人工审核的记录，
包括名称冲突、复用 ID 数和新增数。确认后把参数改成 `--apply` 并使用同一管道。
两批各 50 条在同一事务中完成。首次导入要求前沿池为空，其他池的活跃名称始终禁止写入。
已存在 100 个前沿项目时，预检和执行均添加 --replace-pool。仅软下架退出名单的项目，
保留原 ID 和收藏，留在名单内的项目复用摘要。对比前后 ID 后，仅清理退出项目在 V2 的前沿摘要点，
仅为新增项目生成摘要向量。
导入前逐条核对 GitHub 推送日期、源码、许可证、中文简介，排除清单、书籍、教程和推广。
要求 2025 年起创建、最近 30 天有推送、至少 1 万 Star。所有前沿项目参与周榜和月榜。
常规轮换仅处理原三池。每日快照按 7 天和 30 天分别计算真实变化，缺少基线的窗口按累计 Star
除以仓龄天数（最小为 1），再乘窗口天数估算。两期齐全后综合增速切换为实测。
