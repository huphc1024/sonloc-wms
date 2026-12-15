"""Checks for the pinned WMS pilot snapshot on an empty PostgreSQL 18 database."""

SOURCE_REVISION = "70e43fab223f71e36c4a2cf27d0fd021ad935b36"
PROFILE_NAME = "wms-pilot-fresh-pg18"
EVIDENCE = "db/migration_runner.md#wms-pilot-fresh-pg18"

# The provisioning operator sets the database comment before applying the snapshot.
# It identifies a newly created target independently of the schema and migration ledger.
TARGET = """
current_database() ~ '^wms_pilot_[a-z][a-z0-9_]{1,30}$'
AND current_user = current_database()
AND current_setting('server_version_num')::integer BETWEEN 180000 AND 189999
AND current_setting('server_encoding') = 'UTF8'
AND EXISTS (
    SELECT FROM pg_catalog.pg_database AS database
    WHERE database.datname = current_database()
      AND pg_catalog.pg_get_userbyid(database.datdba) = current_user
      AND pg_catalog.shobj_description(database.oid, 'pg_database')
          = 'TP-022 fresh snapshot: ' || current_database()
)
"""
HISTORY = f"SELECT {TARGET}"
EMPTY = f"""
SELECT ({TARGET})
AND NOT EXISTS (SELECT FROM pg_catalog.pg_extension WHERE extname <> 'plpgsql')
"""

CATALOG = """
SELECT
    (SELECT count(*) = 79
     FROM pg_catalog.pg_class
     WHERE relnamespace = 'public'::regnamespace
       AND relkind IN ('r', 'p') AND relname <> 'wms_migration_ledger')
AND
    (SELECT count(*) = 19 AND bool_and(t.tgenabled IN ('O', 'A'))
     FROM pg_catalog.pg_trigger AS t
     JOIN pg_catalog.pg_class AS relation ON relation.oid = t.tgrelid
     WHERE relation.relnamespace = 'public'::regnamespace AND NOT t.tgisinternal)
AND EXISTS (
    SELECT FROM pg_catalog.pg_extension
    WHERE extname = 'pgcrypto' AND extnamespace = 'public'::regnamespace
)
AND to_regprocedure('public.audit_log_chain_hash()') IS NOT NULL
AND to_regclass('public.vehicle_movements') IS NOT NULL
AND to_regclass('public.customer_users') IS NOT NULL
"""

DATA = """
SELECT EXISTS (
    SELECT FROM public.audit_log_chain_head
    WHERE singleton AND (row_hash = decode('00', 'hex') OR octet_length(row_hash) = 32)
)
   AND EXISTS (SELECT FROM public.channel_recompute_state WHERE only_row)
   AND EXISTS (SELECT FROM public.app_settings WHERE key = 'transfer_order_block_self_approval')
"""
