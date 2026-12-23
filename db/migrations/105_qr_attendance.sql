BEGIN;

CREATE TABLE IF NOT EXISTS attendance_shifts (
    shift_id SERIAL PRIMARY KEY,
    warehouse_id INT NOT NULL REFERENCES warehouses(warehouse_id),
    name VARCHAR(100) NOT NULL,
    starts_at TIMESTAMPTZ NOT NULL,
    ends_at TIMESTAMPTZ NOT NULL,
    late_grace SMALLINT NOT NULL CHECK (late_grace BETWEEN 0 AND 120),
    early_grace SMALLINT NOT NULL CHECK (early_grace BETWEEN 0 AND 120),
    cancelled_at TIMESTAMPTZ,
    CHECK (ends_at > starts_at AND ends_at <= starts_at + INTERVAL '24 hours')
);
CREATE INDEX IF NOT EXISTS ix_attendance_shift_warehouse_date
    ON attendance_shifts (warehouse_id, starts_at);
CREATE UNIQUE INDEX IF NOT EXISTS ux_attendance_active_shift
    ON attendance_shifts (warehouse_id, lower(name), starts_at, ends_at) WHERE cancelled_at IS NULL;

CREATE TABLE IF NOT EXISTS attendance_codes (
    token UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    shift_id INT NOT NULL REFERENCES attendance_shifts(shift_id),
    expires_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_attendance_codes_expiry ON attendance_codes (expires_at);

CREATE TABLE IF NOT EXISTS attendance_entries (
    entry_id SERIAL PRIMARY KEY,
    shift_id INT NOT NULL REFERENCES attendance_shifts(shift_id),
    employee_id UUID NOT NULL,
    employee_name VARCHAR(100) NOT NULL,
    checked_in TIMESTAMPTZ NOT NULL,
    checked_out TIMESTAMPTZ,
    version INT NOT NULL DEFAULT 1,
    UNIQUE (shift_id, employee_id),
    CHECK (checked_out IS NULL OR checked_out > checked_in)
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_attendance_employee_open
    ON attendance_entries (employee_id) WHERE checked_out IS NULL;

CREATE TABLE IF NOT EXISTS attendance_corrections (
    correction_id SERIAL PRIMARY KEY,
    entry_id INT NOT NULL REFERENCES attendance_entries(entry_id),
    actor_id UUID NOT NULL,
    actor_name VARCHAR(100) NOT NULL,
    reason VARCHAR(300) NOT NULL,
    before_in TIMESTAMPTZ,
    before_out TIMESTAMPTZ,
    after_in TIMESTAMPTZ NOT NULL,
    after_out TIMESTAMPTZ NOT NULL,
    changed_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

COMMIT;
