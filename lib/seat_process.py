"""Capture a seat while keeping its descendants inside the attempt lifetime."""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import queue
import signal
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace

# The isolated Windows worker does not inherit the script directory on sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from winio import utf8_stdio
from posix_tree import Descendants
import launch_tree
import preflight

# Tests turn this off to show what an uncontained read leaves behind; production never does.
_CONTAIN = True
_READ_DRAIN_SECONDS = 0.25
_CREATE_SUSPENDED = 0x00000004
# The only access a held member's handle needs: waiting for that process to exit.
_SYNCHRONIZE = 0x00100000
# How often a ticking launch wait asks whether its window has moved.
_INHERITED_TICK_SECONDS = 0.25


class ContainmentRefused(OSError):
    """Windows would not hold a read in a parent-held job; nothing was run."""


class ReadCutShort(OSError):
    """A read's process exited, but something still held its pipe when the drain ended.

    What was captured is only part of the output, so the read fails rather than
    answering with it. The tree has already been stopped when this is raised.

    Design: lib/DESIGN.md#the-entrances-work-before-a-launch
    """

    def __init__(self, command, output, stderr, cleanup_proven):
        super().__init__(f"the read's output was cut short: a process it started kept its pipe "
                         f"open past the read's end: {command!r}")
        self.cmd, self.output, self.stderr, self.cleanup_proven = command, output, stderr, cleanup_proven


_JOB_API = None


def _job_api():
    """The kernel32 and ntdll calls a kill-on-close job needs, bound once per process."""
    global _JOB_API
    if _JOB_API is not None:
        return _JOB_API
    import ctypes
    from ctypes import wintypes

    class BasicLimits(ctypes.Structure):
        _fields_ = [
            ("process_time", ctypes.c_longlong), ("job_time", ctypes.c_longlong),
            ("flags", wintypes.DWORD), ("minimum_working_set", ctypes.c_size_t),
            ("maximum_working_set", ctypes.c_size_t), ("active_processes", wintypes.DWORD),
            ("affinity", ctypes.c_size_t), ("priority", wintypes.DWORD),
            ("scheduling", wintypes.DWORD),
        ]

    class ExtendedLimits(ctypes.Structure):
        _fields_ = [
            ("basic", BasicLimits), ("io_counters", ctypes.c_ulonglong * 6),
            ("process_memory", ctypes.c_size_t), ("job_memory", ctypes.c_size_t),
            ("peak_process_memory", ctypes.c_size_t), ("peak_job_memory", ctypes.c_size_t),
        ]

    class Accounting(ctypes.Structure):
        _fields_ = [
            ("user_time", ctypes.c_longlong), ("kernel_time", ctypes.c_longlong),
            ("period_user_time", ctypes.c_longlong), ("period_kernel_time", ctypes.c_longlong),
            ("page_faults", wintypes.DWORD), ("total_processes", wintypes.DWORD),
            ("active_processes", wintypes.DWORD), ("terminated_processes", wintypes.DWORD),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    signatures = {
        "CreateJobObjectW": ([wintypes.LPVOID, wintypes.LPCWSTR], wintypes.HANDLE),
        "SetInformationJobObject": ([wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD], wintypes.BOOL),
        "QueryInformationJobObject": ([wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD,
                                       ctypes.POINTER(wintypes.DWORD)], wintypes.BOOL),
        "AssignProcessToJobObject": ([wintypes.HANDLE, wintypes.HANDLE], wintypes.BOOL),
        "TerminateJobObject": ([wintypes.HANDLE, wintypes.UINT], wintypes.BOOL),
        "CloseHandle": ([wintypes.HANDLE], wintypes.BOOL),
        "GetCurrentProcess": ([], wintypes.HANDLE),
        "OpenProcess": ([wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE),
        "WaitForSingleObject": ([wintypes.HANDLE, wintypes.DWORD], wintypes.DWORD),
    }
    for name, (arguments, result) in signatures.items():
        function = getattr(kernel, name)
        function.argtypes, function.restype = arguments, result
    ntdll = ctypes.WinDLL("ntdll")
    ntdll.NtResumeProcess.argtypes, ntdll.NtResumeProcess.restype = [wintypes.HANDLE], ctypes.c_long
    _JOB_API = SimpleNamespace(ctypes=ctypes, kernel=kernel, ntdll=ntdll,
                               ExtendedLimits=ExtendedLimits, Accounting=Accounting)
    return _JOB_API


# The worker names a stretch launch's job from launch_tree's variable, then drops it, so the
# launch tree check can open the job by the same name. Design: lib/DESIGN.md#a-builders-own-checks-and-writes
STRETCH_JOB_VARIABLE = launch_tree.JOB_VARIABLE
ERROR_ALREADY_EXISTS = 183


def _kill_on_close_job(api, name=None):
    """A new job whose handle no child inherits; closing it stops everything inside.

    A named job that already exists is refused: the name must identify one launch's tree.
    """
    ctypes = api.ctypes
    ctypes.set_last_error(0)
    handle = api.kernel.CreateJobObjectW(None, name)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    if name is not None and ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        api.kernel.CloseHandle(handle)
        raise OSError(f"a job named {name} already exists")
    limits = api.ExtendedLimits()
    limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE; no breakaway.
    if not api.kernel.SetInformationJobObject(handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
        error = ctypes.WinError(ctypes.get_last_error())
        api.kernel.CloseHandle(handle)
        raise error
    return handle


def _join_kill_on_close_job(name=None):
    """Join a worker-owned Windows job before starting any vendor process."""
    api = _job_api()
    handle = _kill_on_close_job(api, name)
    if not api.kernel.AssignProcessToJobObject(handle, api.kernel.GetCurrentProcess()):
        raise api.ctypes.WinError(api.ctypes.get_last_error())
    # This worker owns the sole non-inherited handle. Its exit (including a
    # timeout kill) closes it and stops the job. Closing it here kills us too.
    return handle


def _worker(command, launched):
    stretch = os.environ.pop(STRETCH_JOB_VARIABLE, None)
    if stretch:
        _join_kill_on_close_job(launch_tree.job_name(stretch))
    else:
        _join_kill_on_close_job()
    child = subprocess.Popen(command, stdin=sys.stdin, stdout=sys.stdout, stderr=sys.stderr)
    try:
        staged = launched.with_suffix(".tmp")
        staged.write_bytes(str(child.pid).encode("ascii"))
        staged.replace(launched)
    except OSError as exc:
        exc.launched = True
        raise
    return child.wait()


def _launch_error(path):
    value = json.loads(path.read_bytes())
    kind = FileNotFoundError if value["missing"] else OSError
    error = kind(value["message"])
    error.launched = value.get("launched", False)
    return error


def _buffered_process(command, *, input, cwd, timeout, env=None):
    """Return captured bytes or raise after terminating the owned process tree."""
    if os.name == "nt":
        with tempfile.TemporaryDirectory(prefix="tradecraft-launch-") as temporary:
            failure = Path(temporary) / "launch-error.json"
            worker = [sys.executable, "-I", "-S", str(Path(__file__).resolve()), str(failure), *command]
            result = subprocess.run(worker, input=input, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, cwd=cwd, timeout=timeout, env=env)
            if failure.exists():
                raise _launch_error(failure)
            return subprocess.CompletedProcess(command, result.returncode, result.stdout, result.stderr)
    descendants = Descendants()
    with descendants.spawn(lambda: subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                                    stderr=subprocess.PIPE, cwd=cwd, env=env,
                                                    start_new_session=True)) as process:
        def stop_tree():
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            descendants.kill()
        try:
            stdout, stderr = process.communicate(input, timeout=timeout)
        except subprocess.TimeoutExpired as initial:
            stop_tree()
            try:
                stdout, stderr = process.communicate(timeout=0.25)
            except subprocess.TimeoutExpired as drain:
                # A descendant can leave the group with setsid() while keeping
                # our pipes. Bound cleanup without discarding received bytes.
                stdout = drain.output if drain.output is not None else initial.output or b""
                stderr = drain.stderr if drain.stderr is not None else initial.stderr or b""
                for stream in (process.stdin, process.stdout, process.stderr):
                    stream.close()
            error = subprocess.TimeoutExpired(command, timeout, output=stdout, stderr=stderr)
            error.cleanup_proven = descendants.finish(time.monotonic() + 0.25)
            raise error from None
        finally:
            stop_tree()
        result = subprocess.CompletedProcess(command, process.returncode, stdout, stderr)
        result.cleanup_proven = descendants.finish(time.monotonic() + 0.25)
        return result


def run_inherited_process(command, *, cwd, timeout, cleanup_deadline, on_tick=None):
    """Bound an owned tree while inheriting all three caller streams.

    The entrance needs a bounded wait, not another pipe-capture layer whose
    forwarding callback could block on the holder's output stream.

    `on_tick`, when given, is called every `_INHERITED_TICK_SECONDS` of the wait and returns
    the current `(wait_end, cleanup_end)` on the monotonic clock, or None to keep
    them; the wait ends at the latest `wait_end` and containment is bounded by the
    latest `cleanup_end`.

    Design: lib/DESIGN.md#a-runs-window-and-the-entrances-cap
    """
    end = time.monotonic() + timeout
    with tempfile.TemporaryDirectory(prefix="tradecraft-launch-") as temporary:
        failure = Path(temporary) / "launch-error.json"
        worker = ([sys.executable, "-I", "-S", str(Path(__file__).resolve()),
                   str(failure), *command] if os.name == "nt" else command)
        descendants = Descendants() if os.name != "nt" else None
        start = lambda: subprocess.Popen(worker, cwd=cwd, start_new_session=os.name != "nt")  # noqa: E731
        child = descendants.spawn(start) if descendants is not None else start()
        def stop():
            if os.name == "nt":
                if child.poll() is None:
                    child.kill()
            else:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                descendants.kill()
        try:
            if on_tick is None:
                child.wait(timeout=max(0, end - time.monotonic()))
            else:
                # The window can move while the child runs, so the wait is re-read each tick.
                while True:
                    try:
                        child.wait(timeout=max(0, min(_INHERITED_TICK_SECONDS, end - time.monotonic())))
                        break
                    except subprocess.TimeoutExpired:
                        pass
                    moved = on_tick()
                    if moved is not None:
                        end, cleanup_deadline = moved
                    if time.monotonic() >= end:
                        raise subprocess.TimeoutExpired(child.args, timeout)
        finally:
            stop()
            if descendants is not None:
                descendants.finish(cleanup_deadline)
            # Never renew a wait beyond the entrance cleanup allowance.
            try:
                child.wait(timeout=max(0, cleanup_deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                pass  # The original timeout still returns unfinished evidence.
        if failure.is_file():
            raise _launch_error(failure)
        return subprocess.CompletedProcess(command, child.returncode)

def _windows_pipe_reader(process, ended):
    """Read only available bytes; never leave a synchronous pipe read pending."""
    import ctypes
    from ctypes import wintypes
    import msvcrt

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.PeekNamedPipe.argtypes = [wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD,
                                    wintypes.LPVOID, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
    kernel.PeekNamedPipe.restype = wintypes.BOOL
    streams = [(name, getattr(process, name)) for name in ("stdout", "stderr")]
    handles = {name: msvcrt.get_osfhandle(stream.fileno()) for name, stream in streams}
    def read_event(timeout):
        for name, stream in streams:
            if name in ended:
                continue
            available = wintypes.DWORD()
            if not kernel.PeekNamedPipe(handles[name], None, 0, None, ctypes.byref(available), None):
                error = ctypes.get_last_error()
                if error in (109, 232):  # Broken pipe / no data: all writers closed.
                    return name, None
                raise ctypes.WinError(error)
            if available.value:
                # Only this thread reads; bytes reported by PeekNamedPipe cannot
                # disappear before this read. Alternate streams to avoid starvation.
                streams.reverse()
                return name, os.read(stream.fileno(), min(available.value, 65536))
        if timeout:
            time.sleep(timeout)
        raise queue.Empty
    return read_event


class DuplexInput:
    """Bounded nonblocking producer, independently drained by the owned writer."""
    def __init__(self, *, limit=2_000_000):
        self.queue = queue.Queue(maxsize=32)
        self.limit = limit
        self.closed = False
        self._lock = threading.Lock()

    def send(self, data):
        with self._lock:
            if self.closed or len(data) > self.limit:
                raise OSError("duplex input closed or message exceeds bound")
            try:
                self.queue.put_nowait(data)
            except queue.Full as exc:
                raise OSError("duplex input queue exceeds bound") from exc

    def close(self):
        with self._lock:
            self.closed = True

    def chunks(self):
        while not self.closed or not self.queue.empty():
            try:
                yield self.queue.get(timeout=0.05)
            except queue.Empty:
                continue


def run_process(command, *, input, cwd, timeout, on_output=None, on_tick=None,
                on_launch=None, env=None, cleanup_deadline=None, on_window=None):
    """Drain both pipes while input is supplied independently of the deadline.

    Callbacks run serially on the calling thread. A blocked stdin or silent
    descendant therefore cannot prevent capture or elapsed checkpoints.
    `on_window`, when given, is asked as `run_inherited_process`'s `on_tick` is, and moves
    the wait and cleanup ends the same way, so a captured launch follows its window too.
    """
    if (not isinstance(input, DuplexInput) and on_output is None and on_tick is None
            and on_launch is None and cleanup_deadline is None and on_window is None):
        return _buffered_process(command, input=input, cwd=cwd, timeout=timeout, env=env)
    deadline = time.monotonic() + timeout
    if os.name != "nt" and env is not None and STRETCH_JOB_VARIABLE in env:
        # Only the Windows worker reads it; a POSIX launch's tree is held by its subreaper.
        env = {name: value for name, value in env.items() if name != STRETCH_JOB_VARIABLE}
    with tempfile.TemporaryDirectory(prefix="tradecraft-launch-") as temporary:
        failure = Path(temporary) / "launch-error.json"
        launched = failure.with_suffix(".started")
        worker = ([sys.executable, "-I", "-S", str(Path(__file__).resolve()),
                   str(failure), *command] if os.name == "nt" else command)
        descendants = Descendants() if os.name != "nt" else None
        start = lambda: subprocess.Popen(  # noqa: E731
            worker, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, cwd=cwd, env=env, bufsize=0,
            start_new_session=os.name != "nt",
        )
        process = descendants.spawn(start) if descendants is not None else start()
        events = queue.Queue()
        captured = {"stdout": bytearray(), "stderr": bytearray()}

        def drain(name):
            try:
                while chunk := os.read(getattr(process, name).fileno(), 65536):
                    events.put((name, chunk))
            except (OSError, ValueError):
                pass
            finally:
                # The reader owns closure; a descendant can retain this pipe
                # after bounded cleanup ends. Never close its pending read from
                # the deadline thread.
                getattr(process, name).close()
                events.put((name, None))

        def supply():
            try:
                chunks = input.chunks() if isinstance(input, DuplexInput) else (input,)
                for chunk in chunks:
                    view = memoryview(chunk)
                    while view:
                        written = process.stdin.write(view)
                        view = view[written:]
            except (BrokenPipeError, OSError, ValueError):
                pass
            finally:
                process.stdin.close()

        def stop_tree():
            if os.name == "nt":
                if process.poll() is None:
                    process.kill()  # Worker closes its kill-on-close job.
            else:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                descendants.kill()

        ended = set()
        stopped = False
        notified = False
        drain_deadline = None
        next_window = time.monotonic() + _INHERITED_TICK_SECONDS

        def drain_end(current):
            end = current + 0.25
            return min(end, cleanup_deadline) if cleanup_deadline is not None else end

        def notify(callback, *args):
            nonlocal drain_deadline
            started = time.monotonic()
            try:
                return callback(*args)
            finally:
                if drain_deadline is not None and not stopped:
                    # After normal exit, the pipe grace bounds waiting for EOF,
                    # not the recorder's work on bytes already received. A slow
                    # checkpoint must not discard the next available chunk.
                    # The invocation's cleanup allowance remains an absolute cap.
                    hard_end = cleanup_deadline if cleanup_deadline is not None else deadline + 0.25
                    drain_deadline = min(hard_end, drain_deadline + time.monotonic() - started)

        def acknowledge():
            nonlocal notified
            if os.name != "nt" or notified:
                return
            try:
                pid = int(launched.read_bytes())
            except (FileNotFoundError, PermissionError):
                # The worker can be replacing the acknowledgement while a
                # Windows reader opens it. Retry on the next bounded poll.
                return
            if on_launch:
                # Recovery must watch the job owner too: a short-lived CLI
                # shim can exit while its vendor and the worker are still live.
                notify(on_launch, process.pid)
            notified = True

        try:
            if os.name == "nt":
                # Thread.start itself waits for its new thread to be scheduled.
                # Poll Windows pipes in the deadline thread, including short Git
                # probes, instead of spending their reserve starting blocked readers.
                threads = []
                read_event = _windows_pipe_reader(process, ended)
            else:
                threads = [threading.Thread(target=drain, args=(name,), daemon=True)
                           for name in captured]
                read_event = events.get
            if input:
                threads.append(threading.Thread(target=supply, daemon=True))
            else:
                process.stdin.close()
            if on_launch and os.name != "nt":
                notify(on_launch, process.pid)
                notified = True
            for thread in threads:
                thread.start()
            while len(ended) < 2 or process.poll() is None:
                acknowledge()
                current = time.monotonic()
                if stopped and descendants is not None:
                    descendants.kill()
                if on_window and not stopped and (current >= deadline or current >= next_window):
                    # Read before the old end stops the launch, so a window moved at its last moment holds.
                    next_window = current + _INHERITED_TICK_SECONDS
                    moved = notify(on_window)
                    if moved is not None:
                        deadline, cleanup_deadline = moved
                    current = time.monotonic()
                if current >= deadline and not stopped:
                    stopped = True
                    stop_tree()
                    drain_deadline = drain_end(current)
                # Even a normally exited parent may leave inherited pipes open.
                if process.poll() is not None and drain_deadline is None:
                    stop_tree()
                    drain_deadline = drain_end(current)
                if drain_deadline is not None and current >= drain_deadline:
                    break
                if on_tick and not stopped:
                    notify(on_tick)
                # A checkpoint can consume the remaining allowance. Recheck
                # after it instead of renewing a wait using the earlier clock.
                current = time.monotonic()
                if not stopped and current >= deadline:
                    continue
                wait_end = drain_deadline if drain_deadline is not None else deadline
                if current >= wait_end:
                    break
                try:
                    name, chunk = read_event(timeout=min(0.05, wait_end - current))
                except queue.Empty:
                    continue
                if chunk is None:
                    ended.add(name)
                else:
                    captured[name].extend(chunk)
                    if on_output:
                        notify(on_output, name, chunk)
            # Retain queued bytes at the bounded drain's edge too.
            while not events.empty():
                if drain_deadline is not None and time.monotonic() >= drain_deadline:
                    break
                name, chunk = events.get_nowait()
                if chunk is None:
                    ended.add(name)
                else:
                    captured[name].extend(chunk)
                    if on_output:
                        notify(on_output, name, chunk)
        finally:
            if isinstance(input, DuplexInput):
                input.close()
            stop_tree()
            # Draining and waiting share one allowance, rather than adding a
            # fresh wait after the drain or after the caller's cleanup deadline.
            wait_end = drain_deadline if drain_deadline is not None else drain_end(time.monotonic())
            cleanup_proven = descendants.finish(wait_end) if descendants is not None else True
            in_flight = sys.exc_info()[1]
            if in_flight is not None:
                in_flight.cleanup_proven = cleanup_proven
            try:
                process.wait(timeout=max(0, wait_end - time.monotonic()))
            except subprocess.TimeoutExpired:
                cleanup_proven = False
            if os.name == "nt":
                # Polling leaves no outstanding read to make close wait for EOF.
                process.stdout.close()
                process.stderr.close()
            # POSIX reader threads close their own handles once reads finish.
            # Never acquire their close/read lock after the drain has expired.
        stdout, stderr = bytes(captured["stdout"]), bytes(captured["stderr"])
        vendor_launched = os.name != "nt" or launched.is_file()
        if stopped:
            error = subprocess.TimeoutExpired(command, timeout, output=stdout, stderr=stderr)
            error.launched = vendor_launched
            error.cleanup_proven = cleanup_proven
            # No acknowledgement is uncertainty if we killed the worker during
            # Popen; it is not proof that a vendor could not have started.
            error.launch_unresolved = not vendor_launched and not failure.is_file()
            raise error
        if failure.exists():
            error = _launch_error(failure)
            error.cleanup_proven = cleanup_proven
            raise error
        result = subprocess.CompletedProcess(command, process.returncode, stdout, stderr)
        result.cleanup_proven = cleanup_proven
        # A pipe still open at the drain's end means this is only part of the output.
        result.output_complete = len(ended) == 2
        return result


def _no_tick():
    pass


def _read_end(timeout, cleanup_deadline, started):
    """The read's own end, early enough that its drain still finishes by the cleanup end."""
    end = started + timeout
    if cleanup_deadline is not None:
        end = min(end, max(started, cleanup_deadline - _READ_DRAIN_SECONDS))
    return end


def _drain_end(now, cleanup_deadline):
    end = now + _READ_DRAIN_SECONDS
    return min(end, cleanup_deadline) if cleanup_deadline is not None else end


def _assign_read(api, job, process):
    """Put the suspended read in its job; a test replaces this to refuse containment."""
    if not api.kernel.AssignProcessToJobObject(job, int(process._handle)):
        raise api.ctypes.WinError(api.ctypes.get_last_error())


def _contain_suspended(process):
    """Hold a still-suspended child in a parent-held kill-on-close job, then let it run.

    The child cannot start anything before it is in the job, so no descendant escapes it.
    """
    try:
        api = _job_api()
        job = _kill_on_close_job(api)
    except (OSError, AttributeError) as exc:
        raise ContainmentRefused(f"job could not be created: {exc}") from exc
    try:
        try:
            _assign_read(api, job, process)
        except OSError as exc:
            raise ContainmentRefused(f"job assignment refused: {exc}") from exc
        # Popen keeps the process handle but not its main thread's handle, and finding that
        # thread means a snapshot of every thread on the machine; NtResumeProcess resumes
        # the process from the handle we already hold.
        status = api.ntdll.NtResumeProcess(int(process._handle))
        if status < 0:
            raise ContainmentRefused(f"resume failed: NTSTATUS {status & 0xFFFFFFFF:#010x}")
    except BaseException:
        api.kernel.CloseHandle(job)  # Kill-on-close also stops a child already assigned.
        raise
    return api, job


def _abandon_suspended(process):
    """Stop a child that never ran because its containment was refused."""
    try:
        process.kill()
    except OSError:
        pass
    try:
        process.wait(timeout=1)
    except subprocess.TimeoutExpired:
        pass
    for stream in (process.stdin, process.stdout, process.stderr):
        if stream is not None:
            stream.close()


JOB_BASIC_ACCOUNTING = 1  # JobObjectBasicAccountingInformation: the job's live process count.
JOB_BASIC_PROCESS_IDS = 3  # JobObjectBasicProcessIdList: the ids of the job's processes.
# A read starts a handful of processes. Past this many, the job still kills the rest when
# it is terminated and closed; they are only not waited on, so `_job_settled` can report
# cleanup proven while one of them is still exiting.
HELD_MEMBERS = 256


def _hold_members(api, job, held):
    """Open every process now in the job, so its exit can be waited for after it leaves."""
    ctypes = api.ctypes

    class Members(ctypes.Structure):
        _fields_ = [("assigned", ctypes.c_ulong), ("listed", ctypes.c_ulong),
                    ("ids", ctypes.c_size_t * HELD_MEMBERS)]

    members = Members()
    api.kernel.QueryInformationJobObject(job, JOB_BASIC_PROCESS_IDS, ctypes.byref(members),
                                         ctypes.sizeof(members), None)
    for pid in members.ids[:min(members.listed, HELD_MEMBERS)]:
        if pid and pid not in held:
            handle = api.kernel.OpenProcess(_SYNCHRONIZE, False, pid)
            if handle:
                held[pid] = handle


def _stop_job(api, job, held):
    _hold_members(api, job, held)
    api.kernel.TerminateJobObject(job, 1)


def _job_settled(api, job, end, held):
    """Whether every process in the job has exited by `end`.

    The job's count drops before a dying process has exited, so the held
    handles are what prove the tree is gone.
    """
    ctypes = api.ctypes
    accounting = api.Accounting()
    try:
        while True:
            _hold_members(api, job, held)
            if not api.kernel.QueryInformationJobObject(job, JOB_BASIC_ACCOUNTING, ctypes.byref(accounting),
                                                        ctypes.sizeof(accounting), None):
                return False
            if accounting.active_processes == 0 and all(
                    api.kernel.WaitForSingleObject(handle, 0) == 0 for handle in held.values()):
                return True
            if time.monotonic() >= end:
                return False
            time.sleep(0.005)
    finally:
        while held:
            api.kernel.CloseHandle(held.popitem()[1])


def _collect(command, process, input, timeout, end, cleanup_deadline, stop, settle, writes=False):
    """Capture a started read until it exits or reaches `end`, then stop what it left behind."""
    captured = {"stdout": bytearray(), "stderr": bytearray()}
    finished = set()

    def drain(name):
        stream = getattr(process, name)
        try:
            while chunk := os.read(stream.fileno(), 65536):
                captured[name].extend(chunk)
            finished.add(name)
        except (OSError, ValueError):
            pass
        finally:
            # The reader owns closure, so no other thread closes a pipe it is reading.
            stream.close()

    def supply():
        try:
            view = memoryview(input)
            while view:
                view = view[process.stdin.write(view):]
        except (OSError, ValueError):
            pass
        finally:
            try:
                process.stdin.close()
            except OSError:
                pass

    readers = [threading.Thread(target=drain, args=(name,), daemon=True) for name in captured]
    stopped = False
    failure = None
    try:
        for reader in readers:
            reader.start()
        if input:
            threading.Thread(target=supply, daemon=True).start()
        else:
            process.stdin.close()
        try:
            process.wait(timeout=max(0, end - time.monotonic()))
        except subprocess.TimeoutExpired:
            stopped = True
    except BaseException as exc:
        failure = exc
        raise
    finally:
        # A normal exit stops leftovers too, exactly as the worker's exit does.
        stop()
        wait_end = _drain_end(time.monotonic(), cleanup_deadline)
        cleanup_proven = settle(wait_end)
        for reader in readers:
            if reader.is_alive():
                reader.join(max(0, wait_end - time.monotonic()))
        try:
            process.wait(timeout=max(0, wait_end - time.monotonic()))
        except subprocess.TimeoutExpired:
            cleanup_proven = False
        if failure is not None:
            failure.cleanup_proven = cleanup_proven
    stdout, stderr = bytes(captured["stdout"]), bytes(captured["stderr"])
    if stopped:
        error = subprocess.TimeoutExpired(command, timeout, output=stdout, stderr=stderr)
        error.cleanup_proven = cleanup_proven
        raise error
    result = subprocess.CompletedProcess(command, process.returncode, stdout, stderr)
    result.cleanup_proven = cleanup_proven
    result.output_complete = finished == set(captured)
    return _whole(command, result, writes)


def _whole(command, result, writes=False):
    """The read route's result, refused when a pipe was still open as its drain ended.

    A write's outcome is its exit status, not its output: one that has already
    happened stands, and only its `output_complete` says the output was cut short.
    """
    if not getattr(result, "output_complete", True) and not writes:
        raise ReadCutShort(command, result.stdout, result.stderr, result.cleanup_proven)
    return result


def _killed(process):
    if process.poll() is None:
        try:
            process.kill()
        except OSError:
            pass


def run_read(command, *, input=b"", cwd, timeout, env=None, cleanup_deadline=None, writes=False):
    """Run one read, contained, without starting a second process to hold it.

    On Windows the caller holds a kill-on-close job the read joins before it
    runs; if Windows refuses that job, the read takes the worker route and the
    run's read-route tally says so. A read never runs uncontained. A read whose
    pipe is still held when its drain ends raises `ReadCutShort` rather than
    returning part of its output as the whole. A Git write the entrance makes
    (`writes=True`) takes this route too, so a hung write is stopped with what it
    started; its exit status is its outcome, so it is reported done or failed
    by that status even when its output was cut short.

    Design: lib/DESIGN.md#the-entrances-work-before-a-launch
    """
    started = time.monotonic()
    end = _read_end(timeout, cleanup_deadline, started)
    pipes = dict(stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                 cwd=cwd, env=env, bufsize=0)
    if not _CONTAIN:
        process = subprocess.Popen(command, **pipes)
        return _collect(command, process, input, timeout, end, cleanup_deadline,
                        lambda: _killed(process), lambda _until: False, writes)
    if os.name != "nt":
        # A process group and the subreaper already contain a POSIX read in this process.
        preflight.note_read(True)
        return _whole(command, run_process(command, input=input, cwd=cwd, timeout=max(0.0, end - started),
                                           on_tick=_no_tick, env=env, cleanup_deadline=cleanup_deadline),
                      writes)
    process = subprocess.Popen(command, creationflags=_CREATE_SUSPENDED, **pipes)
    try:
        api, job = _contain_suspended(process)
    except ContainmentRefused as refused:
        _abandon_suspended(process)
        preflight.note_read(False, str(refused))
        return _whole(command, run_process(command, input=input, cwd=cwd,
                                           timeout=max(0.0, end - time.monotonic()),
                                           on_tick=_no_tick, env=env, cleanup_deadline=cleanup_deadline),
                      writes)
    except BaseException:
        _abandon_suspended(process)
        raise
    preflight.note_read(True)
    held = {}
    try:
        return _collect(command, process, input, timeout, end, cleanup_deadline,
                        lambda: _stop_job(api, job, held),
                        lambda until: _job_settled(api, job, until, held), writes)
    finally:
        api.kernel.CloseHandle(job)  # Kill-on-close: nothing the read started outlives it.


class _Stream:
    """A contained child's pipes, and the time its read has left."""

    def __init__(self, command, process, timeout, end):
        self.command, self.process, self.timeout, self._end = command, process, timeout, end
        self.stdin, self.stdout = process.stdin, process.stdout
        self.expired = False
        self._stderr = bytearray()

    def remaining(self):
        left = self._end - time.monotonic()
        if self.expired or left <= 0:
            raise subprocess.TimeoutExpired(self.command, self.timeout, stderr=self.stderr_output())
        return left

    def stderr_output(self):
        return bytes(self._stderr)


@contextmanager
def stream_read(command, *, cwd, timeout, env=None, cleanup_deadline=None):
    """Yield a contained read's pipes for a caller that must read it piece by piece.

    The same containment as `run_read`. Where Windows refuses the job this
    raises `ContainmentRefused` before anything runs, already counted as a
    fallback in the run's tally; the caller takes its per-read route instead.
    A timer stops the tree at the bound even while a read blocks, and leaving
    the block raises `TimeoutExpired` if that happened.

    Design: lib/DESIGN.md#the-entrances-work-before-a-launch
    """
    started = time.monotonic()
    end = _read_end(timeout, cleanup_deadline, started)
    pipes = dict(stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                 cwd=cwd, env=env, bufsize=0)
    api = job = descendants = None
    if not _CONTAIN:
        process = subprocess.Popen(command, **pipes)
    elif os.name == "nt":
        process = subprocess.Popen(command, creationflags=_CREATE_SUSPENDED, **pipes)
        try:
            api, job = _contain_suspended(process)
        except ContainmentRefused as refused:
            _abandon_suspended(process)
            preflight.note_read(False, str(refused))
            raise
        except BaseException:
            _abandon_suspended(process)
            raise
    else:
        descendants = Descendants()
        process = descendants.spawn(lambda: subprocess.Popen(command, start_new_session=True, **pipes))
    if _CONTAIN:
        preflight.note_read(True)

    held = {}

    def stop():
        if job is not None:
            _stop_job(api, job, held)
        elif descendants is not None:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            descendants.kill()
        else:
            _killed(process)

    stream = _Stream(command, process, timeout, end)

    def drain_errors():
        try:
            while chunk := os.read(process.stderr.fileno(), 65536):
                stream._stderr.extend(chunk)
        except (OSError, ValueError):
            pass
        finally:
            process.stderr.close()

    def expire():
        stream.expired = True
        stop()
        if descendants is not None:
            # An escapee adopted after the stop's one scan still holds the pipe the caller is
            # blocked on, so keep killing until none is left or the drain ends.
            descendants.finish(_drain_end(time.monotonic(), cleanup_deadline))

    errors = threading.Thread(target=drain_errors, daemon=True)
    timer = threading.Timer(max(0.0, end - time.monotonic()), expire)
    timer.daemon = True
    try:
        errors.start()
        timer.start()
        yield stream
    finally:
        timer.cancel()
        if timer.ident is not None:
            # An expiry already running would otherwise stop the tree and mark the read expired
            # while the cleanup below settles and reaps it.
            timer.join()
        try:
            process.stdin.close()
        except OSError:
            pass
        wait_end = _drain_end(time.monotonic(), cleanup_deadline)
        try:
            # A batch reader ends at its input's end; give it the drain to do so.
            process.wait(timeout=max(0, wait_end - time.monotonic()))
        except subprocess.TimeoutExpired:
            pass
        stop()
        if job is not None:
            _job_settled(api, job, wait_end, held)
        elif descendants is not None:
            descendants.finish(wait_end)
        if errors.is_alive():
            errors.join(max(0, wait_end - time.monotonic()))
        try:
            process.wait(timeout=max(0, wait_end - time.monotonic()))
        except subprocess.TimeoutExpired:
            pass
        process.stdout.close()
        if job is not None:
            api.kernel.CloseHandle(job)
    if stream.expired:
        raise subprocess.TimeoutExpired(command, timeout, stderr=stream.stderr_output())


def main():
    utf8_stdio()
    failure = Path(sys.argv[1])
    try:
        return _worker(sys.argv[2:], failure.with_suffix(".started"))
    except OSError as exc:
        value = {"missing": isinstance(exc, FileNotFoundError), "message": str(exc)}
        if getattr(exc, "launched", False):
            value["launched"] = True
        failure.write_bytes(json.dumps(value).encode("utf-8"))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
