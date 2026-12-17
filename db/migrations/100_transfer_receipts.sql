BEGIN;

-- mig 100: freeze the approval-time stock movement of all existing orders,
-- including orders that have only some snapshots approved.
ALTER TABLE transfer_orders
    ADD COLUMN IF NOT EXISTS receipt_mode TEXT NOT NULL DEFAULT 'legacy'
        CHECK (receipt_mode IN ('legacy', 'partial')),
    ADD COLUMN IF NOT EXISTS dispatched_at TIMESTAMPTZ;
ALTER TABLE transfer_orders ALTER COLUMN receipt_mode SET DEFAULT 'partial';

CREATE TABLE IF NOT EXISTS transfer_receipts (
    receipt_id SERIAL PRIMARY KEY,
    to_id INT NOT NULL REFERENCES transfer_orders(to_id),
    receipt_key UUID NOT NULL,
    received_by INT NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    payload JSONB NOT NULL,
    result_status TEXT NOT NULL CHECK (result_status IN ('APPROVED', 'CLOSED')),
    UNIQUE (to_id, receipt_key)
);

CREATE TABLE IF NOT EXISTS transfer_receipt_lines (
    receipt_id INT NOT NULL REFERENCES transfer_receipts(receipt_id),
    to_line_id INT NOT NULL REFERENCES transfer_order_lines(to_line_id),
    good_qty INT NOT NULL CHECK (good_qty >= 0),
    damaged_qty INT NOT NULL CHECK (damaged_qty >= 0),
    excess_qty INT NOT NULL CHECK (excess_qty >= 0),
    PRIMARY KEY (receipt_id, to_line_id)
);

CREATE TABLE IF NOT EXISTS transfer_receipt_exceptions (
    exception_id SERIAL PRIMARY KEY,
    receipt_id INT NOT NULL,
    to_line_id INT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('short', 'damaged', 'over')),
    quantity INT NOT NULL CHECK (quantity > 0),
    resolution TEXT,
    resolved_by INT,
    resolved_at TIMESTAMPTZ,
    reason TEXT,
    FOREIGN KEY (receipt_id, to_line_id)
        REFERENCES transfer_receipt_lines(receipt_id, to_line_id),
    UNIQUE (receipt_id, to_line_id, kind),
    CHECK (resolution IS NULL OR
           (kind = 'short' AND resolution IN ('write_off', 'keep_waiting')) OR
           (kind = 'over' AND resolution IN ('accept_extra', 'reject_extra')) OR
           (kind = 'damaged' AND resolution = 'keep_quarantined')),
    CHECK ((resolution IS NULL AND resolved_by IS NULL AND resolved_at IS NULL AND reason IS NULL)
        OR (resolution IS NOT NULL AND resolved_by IS NOT NULL AND resolved_at IS NOT NULL
            AND reason IS NOT NULL AND length(trim(reason)) > 0))
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_transfer_pending_short
    ON transfer_receipt_exceptions(to_line_id) WHERE kind = 'short' AND resolution IS NULL;

COMMIT;
