"""Reap Linux session-escaping descendants; report unproved containment elsewhere.

Design: lib/DESIGN.md#the-entrances-work-before-a-launch
"""
from __future__ import annotations

import os
from pathlib import Path
import signal
import threading
import time
import weakref

# So a sweep spares a child that another containment, running beside it in this process, still owns.
_OWNED: dict[int, tuple[int, bytes | None]] = {}
_LOCK = threading.RLock()
# A finished containment's entries, queued by its finalizer, which can run mid-scan, and dropped under the lock.
_RELEASED: list[tuple[int, set[int]]] = []


def _release(owner: int, pids: set[int]) -> None:
    _RELEASED.append((owner, pids))


def _drop_released() -> None:
    while _RELEASED:
        owner, pids = _RELEASED.pop()
        for pid in pids:
            if _OWNED.get(pid, (None,))[0] == owner:
                del _OWNED[pid]


def _start_time(pid: int) -> bytes | None:
    """A process's start time since boot, which tells a live process from a later one given its reused pid."""
    try:
        return Path(f"/proc/{pid}/stat").read_bytes().rsplit(b")", 1)[1].split()[19]
    except (OSError, IndexError):
        return None


class Descendants:
    def __init__(self):
        self.available = False
        self.baseline = set()
        self._owned: set[int] = set()
        # Held until this containment is gone, past its own wait on the child it started.
        weakref.finalize(self, _release, id(self), self._owned)
        if not Path("/proc/self/task").is_dir():
            return
        try:
            import ctypes
            libc = ctypes.CDLL(None, use_errno=True)
            # Orphans from this invocation reparent here even after setsid().
            # This stays in the caller's process tree, without a supervisor.
            if libc.prctl(36, 1, 0, 0, 0) != 0:  # PR_SET_CHILD_SUBREAPER
                return
            self.baseline = self.children()
            self.available = True
        except (AttributeError, OSError, ValueError):
            pass

    def spawn(self, start):
        """Start a child under the sweep lock and own it, so no sweep beside this one takes it for an escapee."""
        with _LOCK:
            _drop_released()
            process = start()
            _OWNED[process.pid] = (id(self), _start_time(process.pid))
            self._owned.add(process.pid)
            return process

    def _swept(self):
        # Called under the lock, so no child is started and owned between this scan and the kill after it.
        _drop_released()
        others = {pid for pid, (owner, started) in _OWNED.items()
                  if owner != id(self) and started is not None and _start_time(pid) == started}
        return self.children() - self.baseline - others

    def children(self):
        children = set()
        for task in Path("/proc/self/task").iterdir():
            try:
                children.update(map(int, (task / "children").read_bytes().split()))
            except FileNotFoundError:
                continue  # A reader thread exited while enumerating tasks.
        return children

    def kill(self):
        if not self.available:
            return False
        try:
            with _LOCK:
                self._kill_swept()
            return True
        except (AttributeError, OSError, ValueError):
            self.available = False
            return False

    def _kill_swept(self):
        for pid in self._swept():
            try:
                # pidfd pins the process across the scan/kill race.
                fd = os.pidfd_open(pid)
                try:
                    signal.pidfd_send_signal(fd, signal.SIGKILL)
                finally:
                    os.close(fd)
            except ProcessLookupError:
                pass

    def finish(self, end):
        if not self.kill():
            return False
        while True:
            try:
                with _LOCK:
                    children = self._swept()
                live = []
                for pid in children:
                    try:
                        fields = Path(f"/proc/{pid}/stat").read_bytes().rsplit(b")", 1)[1].split()
                        if fields[0] == b"Z":
                            os.waitpid(pid, os.WNOHANG)
                        else:
                            live.append(pid)
                    except (FileNotFoundError, ChildProcessError):
                        pass
                if not live:
                    return True
                if time.monotonic() >= end:
                    return False
                self.kill()  # A killed escapee can leave another adopted child.
                time.sleep(min(0.005, max(0, end - time.monotonic())))
            except (OSError, ValueError, IndexError):
                return False
