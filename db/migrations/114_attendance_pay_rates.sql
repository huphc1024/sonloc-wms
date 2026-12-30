BEGIN;
CREATE TABLE IF NOT EXISTS attendance_pay_rates (
    warehouse_id INT NOT NULL REFERENCES warehouses(warehouse_id),
    employee_id UUID NOT NULL,
    effective_on DATE NOT NULL,
    hourly_vnd BIGINT NOT NULL CHECK (hourly_vnd BETWEEN 0 AND 999999999),
    PRIMARY KEY (warehouse_id, employee_id, effective_on)
);
COMMIT;
