BEGIN;
ALTER TABLE delivery_stops ADD COLUMN IF NOT EXISTS route_position INT CHECK (route_position > 0);
COMMIT;
