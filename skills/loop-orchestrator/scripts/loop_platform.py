"""Portable OS-backed locks and owned-process-tree termination."""
from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import signal
import subprocess

if os.name == "nt":
    import msvcrt
else:
    import fcntl


@contextmanager
def file_lock(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as stream:
        if stream.tell() == 0:
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        if os.name == "nt":
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            stream.seek(0)
            if os.name == "nt":
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream, fcntl.LOCK_UN)


def resolve_argv(argv):
    """Find argv[0] on PATH the way a shell would.

    On Windows, CreateProcess only finds `.exe` by bare name; `npm`, `npx`,
    `pnpm`, and npm-installed `claude` are `.cmd` shims that need their full
    path. `shutil.which` honours PATHEXT, so it returns `npm.CMD`. A name with a
    path separator is left alone (resolved against cwd by the OS)."""
    program = argv[0]
    if os.sep in program or (os.altsep and os.altsep in program):
        return list(argv)
    found = shutil.which(program)
    return [found, *argv[1:]] if found else list(argv)


def process_options():
    return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}


def terminate_tree(process):
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)
    else:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            pass
        # The parent may exit while a descendant ignores SIGTERM.
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.wait(timeout=10)
