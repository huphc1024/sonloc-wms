BEGIN;

CREATE TABLE IF NOT EXISTS delivery_order_load_plans (
    so_id INTEGER PRIMARY KEY REFERENCES sales_orders (so_id),
    area VARCHAR(120) NOT NULL CHECK (btrim(area) <> ''),
    area_key TEXT NOT NULL CHECK (btrim(area_key) <> ''),
    delivery_on DATE NOT NULL,
    window_start TIME NOT NULL,
    window_end TIME NOT NULL,
    packages INTEGER NOT NULL CHECK (packages > 0),
    weight_kg NUMERIC(12,3) NOT NULL CHECK (weight_kg > 0 AND weight_kg <> 'NaN'::numeric),
    volume_m3 NUMERIC(12,3) NOT NULL CHECK (volume_m3 > 0 AND volume_m3 <> 'NaN'::numeric),
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    CHECK (window_start < window_end)
);

CREATE INDEX IF NOT EXISTS ix_delivery_order_load_plans_date_area
    ON delivery_order_load_plans (delivery_on, area_key, window_start, window_end, so_id);

COMMIT;
