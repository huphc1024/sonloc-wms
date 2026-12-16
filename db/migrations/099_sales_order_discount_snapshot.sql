BEGIN;

ALTER TABLE sales_orders
    ADD COLUMN IF NOT EXISTS goods_subtotal NUMERIC(12, 2),
    ADD COLUMN IF NOT EXISTS sales_discount_percent NUMERIC(5, 2)
        CHECK (sales_discount_percent BETWEEN 0 AND 100),
    ADD COLUMN IF NOT EXISTS sales_discount_amount NUMERIC(12, 2)
        CHECK (sales_discount_amount >= 0),
    ADD COLUMN IF NOT EXISTS sales_currency VARCHAR(8);

COMMIT;
