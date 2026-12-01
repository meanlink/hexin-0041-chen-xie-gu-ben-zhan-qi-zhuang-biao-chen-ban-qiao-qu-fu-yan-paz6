CREATE TABLE frame_fits (
    ref text PRIMARY KEY,
    frame_code text NOT NULL UNIQUE REFERENCES test_frames(code),
    created_by text NOT NULL REFERENCES users(username)
);
CREATE TABLE fit_boards (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    fit_ref text NOT NULL REFERENCES frame_fits(ref),
    board_code text NOT NULL REFERENCES mount_boards(code),
    turn_no smallint NOT NULL CHECK (turn_no >= 1),
    assigned_by text NOT NULL REFERENCES users(username),
    active boolean NOT NULL DEFAULT true,
    state text NOT NULL DEFAULT 'pending_model'
        CHECK (state IN ('pending_model','awaiting_check','swap_needed','ready_to_sign','signed')),
    UNIQUE (fit_ref,board_code),
    UNIQUE (fit_ref,turn_no),
    UNIQUE (fit_ref,id)
);
CREATE UNIQUE INDEX active_fit_board_by_case ON fit_boards(fit_ref) WHERE active;
CREATE UNIQUE INDEX active_fit_slot_by_board ON fit_boards(board_code) WHERE active;

CREATE TABLE fit_forecasts (
    slot_id bigint PRIMARY KEY REFERENCES fit_boards(id),
    humidity_pct numeric(5,2) NOT NULL CHECK (humidity_pct BETWEEN 25 AND 80),
    dwell_hours numeric(5,2) NOT NULL CHECK (dwell_hours BETWEEN 1 AND 96),
    note_count smallint NOT NULL CHECK (note_count BETWEEN 6 AND 60),
    note_digest char(64) NOT NULL,
    posterior_sigma_mm numeric(7,5) NOT NULL CHECK (posterior_sigma_mm > 0)
);
CREATE TABLE forecast_corners (
    slot_id bigint NOT NULL REFERENCES fit_forecasts(slot_id),
    corner text NOT NULL CHECK (corner IN ('NW','NE','SW','SE')),
    estimate_mm numeric(7,5) NOT NULL CHECK (estimate_mm >= 0),
    upper_mm numeric(7,5) NOT NULL CHECK (upper_mm >= estimate_mm),
    PRIMARY KEY (slot_id,corner)
);
