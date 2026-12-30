#!/usr/bin/env python3
"""Host-only invitation management. Passwords are read without echoing or logging."""
from __future__ import annotations
import argparse
import getpass
import json
import os
import sys
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
explicit = dict(os.environ)
load_dotenv(ROOT / ".env")
load_dotenv(ROOT / ".env.local", override=True)
os.environ.update(explicit)
sys.path.insert(0, str(ROOT / "backend"))
from runtime.access import accounts


def new_password():
    password = getpass.getpass("Password (at least 8 characters): ")
    if password != getpass.getpass("Confirm password: "):
        raise ValueError("Passwords do not match.")
    return password


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create")
    create.add_argument("username")
    create.add_argument("--admin", action="store_true")
    create.add_argument("--claim-local", action="store_true", help="Assign existing local research to the first administrator; no data is moved.")
    for name in ("reset-password", "disable", "enable"):
        commands.add_parser(name).add_argument("username")
    commands.add_parser("list")
    commands.add_parser("feedback").add_argument("--output", required=True, help="New private JSON file; existing files are never overwritten.")
    args = parser.parse_args()
    store = accounts()
    if args.command == "create":
        store.create(args.username, new_password(), admin=args.admin, claim_local=args.claim_local)
        print("Account created. Share its credentials privately with the invited researcher.")
    elif args.command == "reset-password":
        store.manage(args.username, password=new_password())
        print("Password reset. All previous sessions are signed out.")
    elif args.command in {"disable", "enable"}:
        store.manage(args.username, enabled=args.command == "enable")
        print("Account updated; existing sessions revoked. Saved research is preserved.")
    elif args.command == "list":
        with store.connect() as db:
            for row in db.execute("SELECT username,role,enabled FROM accounts ORDER BY username"):
                print(f"{row['username']}\t{row['role']}\t{'enabled' if row['enabled'] else 'disabled'}")
    else:
        with store.connect() as db:
            rows = [dict(r) for r in db.execute("SELECT f.*,COALESCE(a.username,'Guest') AS username, COALESCE(d.title,'') AS title, COALESCE(d.reply_email,'') AS reply_email, COALESCE(d.context,'{}') AS context FROM feedback f LEFT JOIN accounts a ON a.id=f.account_id LEFT JOIN feedback_details d ON d.feedback_id=f.id ORDER BY f.created")]
        for row in rows:
            row['context'] = json.loads(row['context'])
        with open(args.output, "x", encoding="utf-8") as handle:
            os.chmod(args.output, 0o600)
            json.dump(rows, handle, ensure_ascii=False, indent=2)
        print(f"Exported {len(rows)} feedback entries. Keep this file private.")


if __name__ == "__main__":
    try:
        main()
    except ValueError as exc:
        raise SystemExit(str(exc))
