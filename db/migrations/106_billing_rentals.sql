BEGIN;

CREATE TABLE IF NOT EXISTS billing_rentals (
    rental_id BIGSERIAL PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('space', 'pallet')),
    warehouse_id INT NOT NULL REFERENCES warehouses(warehouse_id),
    zone_id INT,
    pallet_id BIGINT REFERENCES pallets(pallet_id),
    contract_id BIGINT NOT NULL REFERENCES customer_contracts(contract_id),
    starts_on DATE NOT NULL,
    ends_on DATE,
    returned_on DATE,
    unit TEXT NOT NULL CHECK (unit IN ('FIXED_DAY', 'M2_DAY', 'PALLET_DAY')),
    area_m2 NUMERIC(10,2),
    unit_price_vnd BIGINT NOT NULL CHECK (unit_price_vnd BETWEEN 1 AND 999999999999),
    includes_storage BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_by TEXT NOT NULL,
    returned_by TEXT,
    FOREIGN KEY (zone_id, warehouse_id) REFERENCES zones(zone_id, warehouse_id),
    CHECK (ends_on IS NULL OR ends_on > starts_on),
    CHECK (returned_on IS NULL OR (returned_on >= starts_on AND (ends_on IS NULL OR returned_on <= ends_on))),
    CHECK (
        (kind = 'space' AND pallet_id IS NULL AND (
            (unit = 'FIXED_DAY' AND area_m2 IS NULL) OR
            (unit = 'M2_DAY' AND area_m2 IS NOT NULL AND area_m2 > 0)
        )) OR
        (kind = 'pallet' AND pallet_id IS NOT NULL AND zone_id IS NULL
         AND unit = 'PALLET_DAY' AND area_m2 IS NULL AND NOT includes_storage)
    )
);

CREATE INDEX IF NOT EXISTS ix_billing_rentals_space
    ON billing_rentals (warehouse_id, zone_id, starts_on) WHERE kind = 'space';
CREATE INDEX IF NOT EXISTS ix_billing_rentals_pallet
    ON billing_rentals (pallet_id, starts_on) WHERE kind = 'pallet';

ALTER TABLE billing_events ADD COLUMN IF NOT EXISTS rental_id BIGINT REFERENCES billing_rentals(rental_id);
CREATE INDEX IF NOT EXISTS ix_billing_events_rental
    ON billing_events (rental_id, service_date) WHERE rental_id IS NOT NULL;

COMMIT;
