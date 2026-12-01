from decimal import Decimal
from itertools import product


def seed(conn):
    with conn.cursor() as cursor:
        cursor.executemany(
            """INSERT INTO mount_boards (code,stock_ref,width_mm,height_mm)
               VALUES (%s,%s,%s,%s) ON CONFLICT (code) DO NOTHING""",
            [("BACK-A24", "Loam-24 A blank", 320, 240),
             ("BACK-B18", "Larch-18 spare", 321, 241),
             ("BACK-C09", "Offcut stock 09", 304, 215)],
        )
        conn.execute(
            """INSERT INTO test_frames
               (code,exhibit,opening_width_mm,opening_height_mm,lift_max_mm,edge_spread_max_mm)
               VALUES ('FR-W09','West Hall mock facsimile',322,242,0.700,0.250)
               ON CONFLICT (code) DO NOTHING""",
        )
        readings = []
        for board, humidity, dwell in product(("BACK-A24", "BACK-B18"), (42, 50, 58, 66), (12, 24)):
            correction = Decimal(humidity - 42) / 100 + Decimal(dwell - 12) / 200
            offset = Decimal("0.71") if board == "BACK-A24" else Decimal("0.17")
            readings.append((board, humidity, dwell, offset + correction * Decimal("1.2"),
                             offset + correction * Decimal("0.8"),
                             offset + correction * Decimal("0.7"),
                             offset + correction * Decimal("0.9")))
        cursor.executemany(
            """INSERT INTO humidity_notes
               (board_code,humidity_pct,dwell_hours,northwest_mm,northeast_mm,southwest_mm,southeast_mm,measured_by)
               VALUES (%s,%s,%s,%s,%s,%s,%s,'fixture')
               ON CONFLICT (board_code,humidity_pct,dwell_hours) DO NOTHING""", readings,
        )
