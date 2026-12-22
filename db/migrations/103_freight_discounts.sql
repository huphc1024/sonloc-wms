BEGIN;

ALTER TABLE delivery_trips
    ADD COLUMN IF NOT EXISTS gross_receivable_vnd BIGINT CHECK (gross_receivable_vnd BETWEEN 0 AND 9007199254740991),
    ADD COLUMN IF NOT EXISTS freight_discount_bps INTEGER CHECK (freight_discount_bps BETWEEN 0 AND 10000),
    ADD COLUMN IF NOT EXISTS freight_discount_vnd BIGINT CHECK (freight_discount_vnd BETWEEN 0 AND 9007199254740991);

COMMIT;
