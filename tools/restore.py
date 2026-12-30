"""Restore a backup into an EMPTY database that has the migrations applied.

    BACKUP_KEY=... DATABASE_URL=postgresql://... python tools/restore.py clinic-backup-....bin
Connect as the database owner (not clinic_app).
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from clinic import backup
from clinic.db import q, one, tx, session


def restore(blob):
    tables = backup.read(blob)["tables"]
    with session(), tx():
        busy = [t for t in backup.TABLES if one(f"SELECT 1 FROM cms.{t} LIMIT 1")]
        if busy:
            raise SystemExit("Refusing to restore: these tables are not empty: " + ", ".join(busy))
        for name in backup.TABLES:
            for row in tables.get(name, []):
                cols = ",".join(row)
                marks = ",".join(["%s"] * len(row))
                q(f"INSERT INTO cms.{name}({cols}) OVERRIDING SYSTEM VALUE VALUES({marks})", *row.values())
            if one("SELECT 1 FROM information_schema.columns WHERE table_schema='cms' AND table_name=%s AND column_name='id' "
                   "AND is_identity='YES'", name):
                q(f"SELECT setval(pg_get_serial_sequence('cms.{name}','id'), coalesce(max(id),0)+1, false) FROM cms.{name}")
    return {name: len(tables.get(name, [])) for name in backup.TABLES}


if __name__ == "__main__":
    print(restore(Path(sys.argv[1]).read_bytes()))
    print("Now erase again any patient who asked to be erased after this backup was taken.")
