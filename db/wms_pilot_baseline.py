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
AND NOT EXISTS (
    SELECT FROM (VALUES
        ('ix_vehicle_movements_warehouse_status',
         'CREATE INDEX ix_vehicle_movements_warehouse_status ON public.vehicle_movements USING btree (warehouse_id, status)'),
        ('ix_wave_pick_breakdown_task',
         'CREATE INDEX ix_wave_pick_breakdown_task ON public.wave_pick_breakdown USING btree (pick_task_id)'),
        ('ix_items_owner_customer',
         'CREATE INDEX ix_items_owner_customer ON public.items USING btree (owner_customer_id) WHERE (owner_customer_id IS NOT NULL)'),
        ('ix_sales_orders_customer_ref',
         'CREATE INDEX ix_sales_orders_customer_ref ON public.sales_orders USING btree (customer_ref, status) WHERE (customer_ref IS NOT NULL)')
    ) AS expected(index_name, definition)
    WHERE NOT EXISTS (
        SELECT FROM pg_catalog.pg_index AS idx
        WHERE idx.indexrelid = to_regclass('public.' || expected.index_name)
          AND idx.indisvalid AND idx.indisready
          AND pg_catalog.pg_get_indexdef(idx.indexrelid) = expected.definition
    )
)
AND NOT EXISTS (
    SELECT FROM (VALUES
        ('pick_tasks', 'pick_tasks_so_line_id_fkey',
         'FOREIGN KEY (so_line_id) REFERENCES sales_order_lines(so_line_id) ON DELETE SET NULL'),
        ('wave_pick_breakdown', 'wave_pick_breakdown_so_line_id_fkey',
         'FOREIGN KEY (so_line_id) REFERENCES sales_order_lines(so_line_id) ON DELETE SET NULL'),
        ('items', 'items_owner_customer_id_fkey',
         'FOREIGN KEY (owner_customer_id) REFERENCES customers(canonical_id) ON DELETE RESTRICT'),
        ('sales_orders', 'sales_orders_customer_ref_fkey',
         'FOREIGN KEY (customer_ref) REFERENCES customers(canonical_id) ON DELETE RESTRICT')
    ) AS expected(table_name, constraint_name, definition)
    WHERE NOT EXISTS (
        SELECT FROM pg_catalog.pg_constraint AS con
        WHERE con.conrelid = to_regclass('public.' || expected.table_name)
          AND con.conname = expected.constraint_name AND con.convalidated
          AND pg_catalog.pg_get_constraintdef(con.oid) = expected.definition
    )
)
"""

DATA = """
SELECT EXISTS (
    SELECT FROM public.audit_log_chain_head
    WHERE singleton AND (row_hash = decode('00', 'hex') OR octet_length(row_hash) = 32)
)
   AND EXISTS (SELECT FROM public.channel_recompute_state WHERE only_row)
   AND EXISTS (SELECT FROM public.app_settings WHERE key = 'transfer_order_block_self_approval')
"""
