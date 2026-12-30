"""Shared thread/process lock for legacy JSON stores."""
from __future__ import annotations

import fcntl
from contextlib import contextmanager
from pathlib import Path
from threading import Lock, RLock, local

_guard=Lock()
_locks={}


class PathLock:
    def __init__(self,path):
        self.path=Path(str(Path(path).resolve())+".lock")
        with _guard:
            self.thread_lock=_locks.setdefault(str(self.path),RLock())
        self.local=local()

    def __enter__(self):
        self.thread_lock.acquire()
        try:
            self.path.parent.mkdir(parents=True,exist_ok=True)
            self.local.handle=self.path.open("a")
            fcntl.flock(self.local.handle,fcntl.LOCK_EX)
        except BaseException:
            self.thread_lock.release();raise
        return self

    def __exit__(self,*args):
        try:
            fcntl.flock(self.local.handle,fcntl.LOCK_UN)
            self.local.handle.close()
        finally:
            self.thread_lock.release()
