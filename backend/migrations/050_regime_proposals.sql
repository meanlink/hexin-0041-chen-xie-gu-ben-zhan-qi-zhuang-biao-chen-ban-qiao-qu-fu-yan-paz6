-- Row-wide conditioning-regime proposals and forecast generations.
-- A backing-board turn starts at forecast generation 0 (no forecast).
-- The first forecast for a turn is generation 1.  Accepting a row proposal
-- writes the next generation for every frame in the row at once; older
-- forecasts/checks stay on file against the generation they were measured at.

ALTER TABLE fit_boards ADD COLUMN forecast_generation smallint NOT NULL DEFAULT 0;
UPDATE fit_boards SET forecast_generation = 1
 WHERE id IN (SELECT slot_id FROM fit_forecasts);

ALTER TABLE fit_forecasts ADD COLUMN generation smallint NOT NULL DEFAULT 1;
ALTER TABLE forecast_corners ADD COLUMN generation smallint NOT NULL DEFAULT 1;
ALTER TABLE empty_frame_checks ADD COLUMN generation smallint NOT NULL DEFAULT 1;
ALTER TABLE exhibit_mount_signatures ADD COLUMN generation smallint NOT NULL DEFAULT 1;

ALTER TABLE forecast_corners DROP CONSTRAINT forecast_corners_slot_id_fkey;
ALTER TABLE empty_frame_checks DROP CONSTRAINT empty_frame_checks_slot_id_fkey;
ALTER TABLE exhibit_mount_signatures DROP CONSTRAINT exhibit_mount_signatures_slot_id_fkey;

ALTER TABLE fit_forecasts DROP CONSTRAINT fit_forecasts_pkey;
ALTER TABLE fit_forecasts ADD PRIMARY KEY (slot_id,generation);
ALTER TABLE forecast_corners DROP CONSTRAINT forecast_corners_pkey;
ALTER TABLE forecast_corners ADD PRIMARY KEY (slot_id,generation,corner);
ALTER TABLE forecast_corners
    ADD CONSTRAINT forecast_corners_slot_fkey
    FOREIGN KEY (slot_id,generation) REFERENCES fit_forecasts(slot_id,generation);

ALTER TABLE empty_frame_checks DROP CONSTRAINT empty_frame_checks_pkey;
ALTER TABLE empty_frame_checks ADD PRIMARY KEY (slot_id,generation);
ALTER TABLE empty_frame_checks
    ADD CONSTRAINT empty_frame_checks_slot_fkey
    FOREIGN KEY (slot_id,generation) REFERENCES fit_forecasts(slot_id,generation);

-- Sign-off keeps its one-signature-per-board-turn guarantee (slot ids are
-- unique per turn); only the empty-frame reference becomes generation-qualified.
ALTER TABLE exhibit_mount_signatures
    ADD CONSTRAINT exhibit_mount_signatures_check_fkey
    FOREIGN KEY (slot_id,generation) REFERENCES empty_frame_checks(slot_id,generation);

CREATE TABLE forecast_edges (
    slot_id bigint NOT NULL,
    generation smallint NOT NULL,
    edge text NOT NULL CHECK (edge IN ('north','east','south','west')),
    estimate_mm numeric(7,5) NOT NULL CHECK (estimate_mm >= 0),
    upper_mm numeric(7,5) NOT NULL CHECK (upper_mm >= estimate_mm),
    PRIMARY KEY (slot_id,generation,edge),
    FOREIGN KEY (slot_id,generation) REFERENCES fit_forecasts(slot_id,generation)
);

CREATE TABLE regime_proposals (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ref text NOT NULL UNIQUE,
    row_code text NOT NULL DEFAULT '',
    humidity_pct numeric(5,2) CHECK (humidity_pct BETWEEN 25 AND 80),
    dwell_hours numeric(5,2) CHECK (dwell_hours BETWEEN 1 AND 96),
    status text NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending','accepted','rejected','revoked','failed')),
    job_id bigint REFERENCES jobs(id),
    attempt smallint NOT NULL DEFAULT 1 CHECK (attempt >= 1),
    reason text,
    created_by text NOT NULL REFERENCES users(username),
    created_at timestamptz NOT NULL DEFAULT now(),
    decided_at timestamptz
);

CREATE TABLE regime_proposal_frames (
    proposal_id bigint NOT NULL REFERENCES regime_proposals(id) ON DELETE CASCADE,
    fit_ref text NOT NULL REFERENCES frame_fits(ref),
    slot_id bigint NOT NULL REFERENCES fit_boards(id),
    board_code text NOT NULL REFERENCES mount_boards(code),
    turn_no smallint NOT NULL CHECK (turn_no >= 1),
    lift_max_mm numeric(5,3) NOT NULL CHECK (lift_max_mm > 0),
    edge_spread_max_mm numeric(5,3) NOT NULL CHECK (edge_spread_max_mm > 0),
    humidity_pct numeric(5,2) NOT NULL CHECK (humidity_pct BETWEEN 25 AND 80),
    dwell_hours numeric(5,2) NOT NULL CHECK (dwell_hours BETWEEN 1 AND 96),
    note_count smallint NOT NULL DEFAULT 0 CHECK (note_count BETWEEN 0 AND 60),
    note_digest char(64) NOT NULL,
    readings jsonb NOT NULL,
    posterior_sigma_mm numeric(7,5),
    outcome text NOT NULL DEFAULT 'pending'
        CHECK (outcome IN ('pending','pass','fail','revoked','error')),
    reason text,
    generation smallint,
    open boolean NOT NULL DEFAULT true,
    PRIMARY KEY (proposal_id,fit_ref)
);
CREATE UNIQUE INDEX regime_open_frame ON regime_proposal_frames(fit_ref) WHERE open;

CREATE TABLE regime_proposal_corners (
    proposal_id bigint NOT NULL,
    fit_ref text NOT NULL,
    corner text NOT NULL CHECK (corner IN ('NW','NE','SW','SE')),
    estimate_mm numeric(7,5) NOT NULL CHECK (estimate_mm >= 0),
    upper_mm numeric(7,5) NOT NULL CHECK (upper_mm >= estimate_mm),
    limit_mm numeric(5,3) NOT NULL,
    clear boolean NOT NULL,
    PRIMARY KEY (proposal_id,fit_ref,corner),
    FOREIGN KEY (proposal_id,fit_ref) REFERENCES regime_proposal_frames(proposal_id,fit_ref) ON DELETE CASCADE
);

CREATE TABLE regime_proposal_edges (
    proposal_id bigint NOT NULL,
    fit_ref text NOT NULL,
    edge text NOT NULL CHECK (edge IN ('north','east','south','west')),
    estimate_mm numeric(7,5) NOT NULL CHECK (estimate_mm >= 0),
    upper_mm numeric(7,5) NOT NULL CHECK (upper_mm >= estimate_mm),
    limit_mm numeric(5,3) NOT NULL,
    clear boolean NOT NULL,
    PRIMARY KEY (proposal_id,fit_ref,edge),
    FOREIGN KEY (proposal_id,fit_ref) REFERENCES regime_proposal_frames(proposal_id,fit_ref) ON DELETE CASCADE
);
