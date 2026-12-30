"""Offline retention maintenance. Default: preview 30-day-old Trash only."""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from runtime.studio_store import StudioStore
from runtime.lifecycle import expired_trash, purge_thread, cleanup_pending


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('database', type=Path, help='One account workspace studio.sqlite; server must be stopped for --apply')
    parser.add_argument('--days', type=int, default=30)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--server-stopped', action='store_true', help='Operator confirms all writers have stopped')
    args = parser.parse_args()
    if not args.database.is_file(): parser.error('Database does not exist')
    if args.apply and not args.server_stopped: parser.error('--apply requires --server-stopped')
    store = StudioStore(args.database)
    candidates = expired_trash(store, args.days)
    result = {'mode': 'apply' if args.apply else 'preview', 'retention_days': args.days, 'candidates': candidates}
    if args.apply:
        result['results'] = [purge_thread(store, ident, ident) for ident in candidates]
        result['pending_file_cleanup'] = cleanup_pending(store)
    print(json.dumps(result, indent=2))

if __name__ == '__main__': main()
