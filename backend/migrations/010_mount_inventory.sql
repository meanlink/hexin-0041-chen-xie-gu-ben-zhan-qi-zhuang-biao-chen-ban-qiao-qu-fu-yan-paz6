CREATE TABLE mount_boards (
    code text PRIMARY KEY,
    stock_ref text NOT NULL,
    width_mm int NOT NULL CHECK (width_mm BETWEEN 80 AND 1600),
    height_mm int NOT NULL CHECK (height_mm BETWEEN 80 AND 1600)
);
CREATE TABLE test_frames (
    code text PRIMARY KEY,
    exhibit text NOT NULL,
    opening_width_mm int NOT NULL CHECK (opening_width_mm BETWEEN 80 AND 1600),
    opening_height_mm int NOT NULL CHECK (opening_height_mm BETWEEN 80 AND 1600),
    lift_max_mm numeric(5,3) NOT NULL CHECK (lift_max_mm > 0),
    edge_spread_max_mm numeric(5,3) NOT NULL CHECK (edge_spread_max_mm > 0)
);
