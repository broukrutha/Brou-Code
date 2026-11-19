---
name: database-migrations
description: Change a database schema safely: additive steps, backfills, backward compatibility, indexes, rollback.
---
# Database migrations

1. Prefer additive changes: add a nullable column, backfill it, switch reads, then (later) drop the old one.
2. Never rename or drop a column that running code still reads; deploy code that handles both first.
3. Write migrations as idempotent, ordered files; include the down/rollback step when the tool supports it.
4. Backfill in batches for large tables; avoid long locks.
5. Add indexes for new WHERE / JOIN / ORDER BY columns; check the query plan if you can.
6. Test: migrate an empty database, migrate a database with old-format data, and run the app's tests after migrating.
