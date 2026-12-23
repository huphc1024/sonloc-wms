BEGIN;

CREATE TABLE IF NOT EXISTS survey_prospects (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID UNIQUE NOT NULL,
    original_input JSONB NOT NULL,
    name VARCHAR(120) NOT NULL,
    area VARCHAR(120) NOT NULL,
    address VARCHAR(250) NOT NULL,
    latitude DOUBLE PRECISION NOT NULL CHECK (latitude BETWEEN -85 AND 85),
    longitude DOUBLE PRECISION NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    status VARCHAR(20) NOT NULL CHECK (status IN ('new', 'visited', 'follow_up', 'qualified', 'archived')),
    needs VARCHAR(20) NOT NULL CHECK (needs IN ('warehouse', 'transport', 'both', 'unknown')),
    notes VARCHAR(1000) NOT NULL,
    follow_up_on DATE,
    version INT NOT NULL DEFAULT 1 CHECK (version >= 1),
    created_by TEXT NOT NULL,
    updated_by TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE INDEX IF NOT EXISTS ix_survey_prospects_created ON survey_prospects (created_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS ix_survey_prospects_area ON survey_prospects (area);

COMMIT;
