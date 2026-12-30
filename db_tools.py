"""Private SQLite backup and restore. Never overwrite an existing database."""
import argparse
import os
from pathlib import Path
import sqlite3


def copy_database(source, destination):
    source = Path(source).resolve()
    destination = Path(destination).absolute()
    # The source must exist; exclusive creation prevents accidental overwrites.
    src = sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=5)
    try:
        fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.close(fd)
        try:
            dst = sqlite3.connect(destination, timeout=5)
            try:
                src.backup(dst)
                tables = {row[0] for row in dst.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")}
                if not {"requests", "metrics"} <= tables:
                    raise ValueError("Not a CivicOps database.")
                with dst:
                    # Operational credentials and login lockouts must not be restored.
                    for table in ("account_sessions", "admin_sessions", "login_limits", "submission_limits"):
                        if table in tables:
                            dst.execute("DELETE FROM " + table)
                if dst.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValueError("Database integrity check failed.")
                if dst.execute("PRAGMA foreign_key_check").fetchone():
                    raise ValueError("Database foreign key check failed.")
                # Erase deleted session rows from the copied file before distribution.
                dst.execute("VACUUM")
            finally:
                dst.close()
        except BaseException:
            destination.unlink(missing_ok=True)
            raise
    finally:
        src.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("backup", "restore"))
    parser.add_argument("source")
    parser.add_argument("destination")
    args = parser.parse_args()
    copy_database(args.source, args.destination)
    print("Private database copy verified. Keep it off GitHub. Start a new session after restore.")


if __name__ == "__main__":
    main()
