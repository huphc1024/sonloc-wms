BEGIN;

-- mig 101: one client operation can create two physical return receipts.
-- Pre-migration receipts and PO receipts deliberately have no classification.
CREATE TABLE IF NOT EXISTS rma_receipt_requests (
    receipt_key UUID PRIMARY KEY,
    so_id INT NOT NULL REFERENCES sales_orders(so_id),
    payload JSONB NOT NULL,
    result_status TEXT NOT NULL CHECK (result_status IN ('PARTIALLY_RECEIVED','RECEIVED'))
);

ALTER TABLE item_receipts
    ADD COLUMN IF NOT EXISTS rma_receipt_key UUID REFERENCES rma_receipt_requests(receipt_key),
    ADD COLUMN IF NOT EXISTS rma_disposition TEXT CHECK (rma_disposition IN ('good','quarantine')),
    ADD COLUMN IF NOT EXISTS rma_bin_code VARCHAR(50);

CREATE UNIQUE INDEX IF NOT EXISTS ux_rma_receipt_group
    ON item_receipts(rma_receipt_key, rma_disposition) WHERE rma_receipt_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_item_receipts_return
    ON item_receipts(so_id, receipt_id) WHERE so_id IS NOT NULL;

COMMIT;
