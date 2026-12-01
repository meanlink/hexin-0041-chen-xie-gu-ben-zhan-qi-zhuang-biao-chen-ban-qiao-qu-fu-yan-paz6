CREATE TABLE empty_frame_checks (
    slot_id bigint PRIMARY KEY REFERENCES fit_forecasts(slot_id),
    northwest_mm numeric(5,3) NOT NULL CHECK (northwest_mm BETWEEN 0 AND 10),
    northeast_mm numeric(5,3) NOT NULL CHECK (northeast_mm BETWEEN 0 AND 10),
    southwest_mm numeric(5,3) NOT NULL CHECK (southwest_mm BETWEEN 0 AND 10),
    southeast_mm numeric(5,3) NOT NULL CHECK (southeast_mm BETWEEN 0 AND 10),
    maximum_lift_mm numeric(5,3) NOT NULL,
    maximum_edge_spread_mm numeric(5,3) NOT NULL,
    checked_by text NOT NULL REFERENCES users(username),
    outcome text NOT NULL CHECK (outcome IN ('clear_mock','edge_binds'))
);
CREATE TABLE exhibit_mount_signatures (
    fit_ref text PRIMARY KEY,
    slot_id bigint NOT NULL UNIQUE REFERENCES empty_frame_checks(slot_id),
    signed_by text NOT NULL REFERENCES users(username),
    signed_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (fit_ref,slot_id) REFERENCES fit_boards(fit_ref,id)
);
