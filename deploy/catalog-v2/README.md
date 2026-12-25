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

## 3 · Stage and align IDs

Deploy compatible readers **with visibility filtering enabled before any shadow writes**. Verify this applies to every list and search, including BM25. Keep direct detail and favorites accessible. Ensure the release passes all named environment settings through Compose. With an approved bundle on the import host, supply MYSQL_PWD via the secret manager. Writes require --apply, a user and a database. The importer only connects to 127.0.0.1.

```bash
(
  cd deploy/catalog-v2
  python -m pip install 'PyMySQL[rsa]>=1.1,<2'
  python -m collector.import_stage out/catalog_v2.jsonl --apply --approved --shadow \
    --user "$DB_USER" --database "$DB" --port "$DB_PORT" --batch-size 50 --sleep-ms 200
)
mysql --login-path=catalog "$DB" -e "SELECT pool_type,track,COUNT(*) FROM repo_catalog_stage WHERE audit_status='approved' GROUP BY pool_type,track; SELECT status FROM catalog_batches WHERE catalog_version=2"
```

One importer at a time. To stage pending review only, omit --approved and --shadow. Retry a partial staging batch using the same file and settings. Resolve stale names before reloading a different bundle. Existing IDs and V1 content stay intact. New rows are invisible. Begin daily snapshot collection with the compatible backend as soon as IDs exist.

## 4 · Prepare vectors

The V2 worker must support approved stage metadata and IDs including hidden rows, and write payloads with future visibility. Check that integration before running it. Create the collection only if absent. Use separate worker configuration and keep live readers on repo_chunks.

```bash
curl -fsS -X PUT "$QDRANT_URL/collections/repo_chunks_v2" -H 'Content-Type: application/json' \
  -d '{"vectors":{"size":1024,"distance":"Cosine","on_disk":true},"quantization_config":{"scalar":{"type":"int8","always_ram":false}}}'
QDRANT_COLLECTION=repo_chunks_v2 SUMMARY_BACKFILL_RPS=0.6 WORKER_ENABLED=true \
  docker compose up -d --no-deps ingest-worker
docker stats --no-stream
curl -fsS "$QDRANT_URL/collections/repo_chunks_v2"
```

Use bge-m3, batch 16, 192 MB worker limit, on-disk Qdrant under 160 MB, INT8 with rescoring. Reuse unchanged SHA documents. Write summary chunks only for trending. Check the leading 100 from each track and skill first. Require at least 2,850 distinct approved repository IDs in the new collection, verified by scrolling payload IDs against stage. A point count alone is insufficient. Stop for 429 backoff, resource pressure or frontend 5xx ≥0.5%.

## 5 · Switch or roll back

Schedule low traffic. Verify a shadow_loaded batch, backup, approved counts, tag backfill plan, Qdrant coverage and release environment passthrough. Pause the worker. SQL refuses an incomplete batch, preserves IDs and writes visibility and batch state in one transaction. External services switch separately. Rebuild tag associations using the compatible backend, retaining V1 associations or their backup. The single-column slug constraint prevents duplicate namespaces until Phase 6.

```bash
docker compose stop ingest-worker
mysql --login-path=catalog "$DB" < deploy/catalog-v2/03_cutover_v2.sql
export CATALOG_FILTER_IN_CATALOG=true CATALOG_CACHE_PREFIX=v2 QDRANT_COLLECTION=repo_chunks_v2
export MATCH_CACHE_VERSION=v8 SYNC_MODE=v2 SYNC_ENABLED=false WORKER_ENABLED=false
docker compose up -d --no-deps --wait backend
docker compose up -d --no-deps --wait llm-service
curl -fsS "$BASE_URL/api/health"
curl -fsS "$BASE_URL/ai/health"
curl -fsS "$BASE_URL/api/meta"
curl -fsS "$BASE_URL/api/repos/rank?type=total"
```

Restart clears process-local BM25. Verify the new index and cache namespace. On failed health, wrong visibility or 5xx over 1%, immediately restore while the rollback window is open. Do not rerun cutover over an active batch.

```bash
mysql --login-path=catalog "$DB" < deploy/catalog-v2/04_rollback_v1.sql
export QDRANT_COLLECTION=repo_chunks CATALOG_CACHE_PREFIX=v1 MATCH_CACHE_VERSION=v7
export SYNC_ENABLED=false WORKER_ENABLED=false SYNC_MODE=v1 CATALOG_FILTER_IN_CATALOG=true
docker compose up -d --no-deps --wait backend
docker compose up -d --no-deps --wait llm-service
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
SYNC_ENABLED=true SYNC_MODE=v2 docker compose up -d --no-deps --wait backend
```

05 checks active batch age, composite uniqueness and c/cpp/csharp backfill. It removes only redundant associations and documents for offline V1 rows without favorites. Repository rows remain for direct links. Index removal uses a separate online DDL operation after commit. Reconcile language Java and topic java after removing the old index. Retire repo_chunks and the offline backup only by a separate reviewed operation after rollback is closed. Persist the approved service configuration in deployment management.
