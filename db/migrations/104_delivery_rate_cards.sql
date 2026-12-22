BEGIN;

ALTER TABLE delivery_stops ADD COLUMN IF NOT EXISTS freight_customer_code VARCHAR(50);
ALTER TABLE delivery_trips ADD COLUMN IF NOT EXISTS freight_rate_snapshot JSONB;

CREATE TABLE IF NOT EXISTS delivery_rate_cards (
    rate_card_id SERIAL PRIMARY KEY,
    rate_card_code VARCHAR(80) NOT NULL,
    warehouse_id INT NOT NULL REFERENCES warehouses(warehouse_id),
    customer_code VARCHAR(50) NOT NULL,
    carrier_name VARCHAR(200) NOT NULL,
    route_code VARCHAR(80) NOT NULL,
    effective_from DATE NOT NULL,
    effective_to DATE,
    package_receivable_vnd BIGINT NOT NULL CHECK (package_receivable_vnd BETWEEN 0 AND 9007199254740991),
    package_payable_vnd BIGINT NOT NULL CHECK (package_payable_vnd BETWEEN 0 AND 9007199254740991),
    redelivery_receivable_vnd BIGINT NOT NULL CHECK (redelivery_receivable_vnd BETWEEN 0 AND 9007199254740991),
    redelivery_payable_vnd BIGINT NOT NULL CHECK (redelivery_payable_vnd BETWEEN 0 AND 9007199254740991),
    created_by VARCHAR(100) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (effective_to IS NULL OR effective_to >= effective_from)
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_delivery_rate_cards_version ON delivery_rate_cards
    (warehouse_id, customer_code, lower(carrier_name), route_code, effective_from DESC);

COMMIT;
