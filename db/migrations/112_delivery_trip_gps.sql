BEGIN;
ALTER TABLE delivery_trips ADD COLUMN IF NOT EXISTS driver_user_id INT REFERENCES users(user_id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS ix_delivery_trips_driver ON delivery_trips(driver_user_id) WHERE driver_user_id IS NOT NULL;
CREATE TABLE IF NOT EXISTS delivery_trip_location (
    trip_id INT PRIMARY KEY REFERENCES delivery_trips(trip_id) ON DELETE CASCADE,
    sharing_id UUID NOT NULL,
    latitude DOUBLE PRECISION,
    longitude DOUBLE PRECISION,
    accuracy_m DOUBLE PRECISION,
    updated_at TIMESTAMPTZ
);
COMMIT;
