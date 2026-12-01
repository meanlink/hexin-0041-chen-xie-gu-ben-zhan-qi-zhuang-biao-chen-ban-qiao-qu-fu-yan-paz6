CREATE TABLE humidity_notes (
    board_code text NOT NULL REFERENCES mount_boards(code),
    humidity_pct numeric(5,2) NOT NULL CHECK (humidity_pct BETWEEN 25 AND 80),
    dwell_hours numeric(5,2) NOT NULL CHECK (dwell_hours BETWEEN 1 AND 96),
    northwest_mm numeric(5,3) NOT NULL CHECK (northwest_mm BETWEEN 0 AND 10),
    northeast_mm numeric(5,3) NOT NULL CHECK (northeast_mm BETWEEN 0 AND 10),
    southwest_mm numeric(5,3) NOT NULL CHECK (southwest_mm BETWEEN 0 AND 10),
    southeast_mm numeric(5,3) NOT NULL CHECK (southeast_mm BETWEEN 0 AND 10),
    measured_by text NOT NULL,
    PRIMARY KEY (board_code,humidity_pct,dwell_hours)
);
