BEGIN;

-- mig 102: logistics packages and freight only. No inventory or billing postings.
CREATE TABLE IF NOT EXISTS delivery_trips (
    trip_id SERIAL PRIMARY KEY,
    trip_number TEXT GENERATED ALWAYS AS ('DT-' || trip_id::text) STORED UNIQUE,
    warehouse_id INT NOT NULL REFERENCES warehouses(warehouse_id),
    carrier_name VARCHAR(200) NOT NULL,
    vehicle_plate VARCHAR(32),
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','dispatched','delivered','settled')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_by VARCHAR(100) NOT NULL,
    dispatched_at TIMESTAMPTZ,
    dispatched_by VARCHAR(100),
    declared_receivable_vnd BIGINT CHECK (declared_receivable_vnd BETWEEN 0 AND 9007199254740991),
    declared_payable_vnd BIGINT CHECK (declared_payable_vnd BETWEEN 0 AND 9007199254740991),
    final_receivable_vnd BIGINT CHECK (final_receivable_vnd BETWEEN 0 AND 9007199254740991),
    final_payable_vnd BIGINT CHECK (final_payable_vnd BETWEEN 0 AND 9007199254740991),
    settlement_reason VARCHAR(500),
    settled_at TIMESTAMPTZ,
    settled_by VARCHAR(100),
    CHECK ((declared_receivable_vnd IS NULL) = (declared_payable_vnd IS NULL)),
    CHECK ((status = 'draft') = (dispatched_at IS NULL)),
    CHECK ((status = 'settled') = (settled_at IS NOT NULL)),
    CHECK ((status = 'settled') = (settled_by IS NOT NULL)),
    CHECK ((status = 'settled') = (final_receivable_vnd IS NOT NULL)),
    CHECK ((status = 'settled') = (final_payable_vnd IS NOT NULL)),
    CHECK (status <> 'settled' OR (declared_receivable_vnd IS NOT NULL AND
          ((final_receivable_vnd = declared_receivable_vnd AND final_payable_vnd = declared_payable_vnd)
           OR NULLIF(btrim(settlement_reason), '') IS NOT NULL)))
);
CREATE INDEX IF NOT EXISTS ix_delivery_trips_warehouse ON delivery_trips(warehouse_id, trip_id DESC);
CREATE INDEX IF NOT EXISTS ix_delivery_trips_settled ON delivery_trips(settled_at) WHERE status='settled';

CREATE TABLE IF NOT EXISTS delivery_stops (
    stop_id SERIAL PRIMARY KEY,
    trip_id INT NOT NULL REFERENCES delivery_trips(trip_id),
    so_id INT NOT NULL UNIQUE REFERENCES sales_orders(so_id),
    so_number VARCHAR(128) NOT NULL,
    delivery_address TEXT,
    planned_packages INT NOT NULL CHECK (planned_packages > 0),
    delivered_packages INT NOT NULL DEFAULT 0 CHECK (delivered_packages BETWEEN 0 AND planned_packages)
);
CREATE INDEX IF NOT EXISTS ix_delivery_stops_trip ON delivery_stops(trip_id, stop_id);

CREATE TABLE IF NOT EXISTS delivery_attempts (
    attempt_id SERIAL PRIMARY KEY,
    stop_id INT NOT NULL REFERENCES delivery_stops(stop_id),
    delivered_packages INT NOT NULL CHECK (delivered_packages >= 0),
    pod_reference VARCHAR(128),
    exception_reason VARCHAR(500),
    recorded_by VARCHAR(100) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (delivered_packages = 0 OR NULLIF(btrim(pod_reference), '') IS NOT NULL),
    CHECK (delivered_packages > 0 OR NULLIF(btrim(exception_reason), '') IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS ix_delivery_attempts_stop ON delivery_attempts(stop_id, attempt_id);

CREATE TABLE IF NOT EXISTS delivery_trip_requests (
    request_id VARCHAR(128) PRIMARY KEY,
    fingerprint CHAR(64) NOT NULL,
    trip_id INT NOT NULL REFERENCES delivery_trips(trip_id),
    result JSONB NOT NULL
);

COMMIT;
