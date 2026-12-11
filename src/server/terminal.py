"""Cross-platform terminal session management (POSIX PTY on Linux/macOS, ConPTY/PowerShell on Windows)."""
import asyncio
import json
import os
import signal
import struct
import subprocess
import sys
import threading

if os.name == "posix":
    import fcntl
    import pty
    import termios

from .config import HOME
from .db import now
from .os_adapters import IS_MACOS, get_adapter


class TermClient:
    def __init__(self, send_bytes_fn, send_text_fn):
        self.send_bytes_fn = send_bytes_fn
        self.send_text_fn = send_text_fn
        self.q = asyncio.Queue()
        self.task = asyncio.ensure_future(self.run())

    async def run(self):
        try:
            while True:
                m = await self.q.get()
                if m is None:
                    return
                if isinstance(m, bytes):
                    await self.send_bytes_fn(m)
                else:
                    await self.send_text_fn(m)
        except Exception:
            pass

    def send(self, m):
        self.q.put_nowait(m)

    def close(self):
        self.q.put_nowait(None)


class Term:
    def __init__(self, tid: str, name: str, cols: int, rows: int, owner: int):
        self.id = tid
        self.name = name
        self.created = now()
        self.owner = owner
        self.clients = set()
        self.buf = bytearray()
        self.alive = True
        self.code = None
        self._win_proc = None
        self._win_pty = None
        self._loop = asyncio.get_event_loop()

        if os.name == "posix":
            self._init_posix(cols, rows)
        else:
            self._init_windows(cols, rows)

    def _clean_env(self) -> dict:
        env = {k: v for k, v in os.environ.items() if not k.startswith("RDX_") and k not in ("VIRTUAL_ENV", "PYTHONPATH")}
        env.update(TERM="xterm-256color", COLORTERM="truecolor")
        if os.name == "posix":
            env.update(LANG=env.get("LANG", "C.UTF-8"), HOME=str(HOME), PWD=str(HOME))
        return env

    def _init_posix(self, cols: int, rows: int):
        shell = get_adapter().default_shell()
        env = self._clean_env()
        pid, fd = pty.fork()
        if pid == 0:
            try:
                os.chdir(HOME)
                os.execvpe(shell, [shell, "-l"], env)
            finally:
                os._exit(127)
        self.pid = pid
        self.fd = fd
        fl = fcntl.fcntl(fd, fcntl.F_GETFL)
        fcntl.fcntl(fd, fcntl.F_SETFL, fl | os.O_NONBLOCK)
        self.resize(cols, rows)
        self._loop.add_reader(fd, self.on_read)

    def _init_windows(self, cols: int, rows: int):
        shell = get_adapter().default_shell()
        env = self._clean_env()
        self.pid = 0
        self.fd = -1
        # Prefer ConPTY via pywinpty when installed
        try:
            from winpty import PtyProcess  # type: ignore

            pty_proc = PtyProcess.spawn(shell, cwd=str(HOME), env=env, dimensions=(max(2, rows), max(2, cols)))
            self._win_pty = pty_proc
            self.pid = getattr(pty_proc, "pid", 0) or 0
            threading.Thread(target=self._win_pty_reader, daemon=True).start()
            return
        except Exception:
            pass

        # Fallback: interactive PowerShell / cmd.exe pipe
        args = [shell, "-NoLogo", "-NoProfile", "-NoExit"] if "powershell" in shell.lower() or "pwsh" in shell.lower() else [shell]
        proc = subprocess.Popen(
            args,
            cwd=str(HOME),
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
        )
        self._win_proc = proc
        self.pid = proc.pid
        threading.Thread(target=self._win_pipe_reader, daemon=True).start()

    def _emit_data(self, data: bytes):
        if not data:
            return self.finish()
        self.buf += data
        if len(self.buf) > 400000:
            del self.buf[:len(self.buf) - 300000]
        for c in list(self.clients):
            c.send(data)

    def _win_pty_reader(self):
        try:
            while self.alive and self._win_pty is not None:
                chunk = self._win_pty.read(4096)
                if not chunk:
                    break
                data = chunk.encode("utf-8", errors="replace") if isinstance(chunk, str) else bytes(chunk)
                self._loop.call_soon_threadsafe(self._emit_data, data)
        except Exception:
            pass
        self._loop.call_soon_threadsafe(self.finish)

    def _win_pipe_reader(self):
        try:
            out = self._win_proc.stdout
            while self.alive and out is not None:
                chunk = out.read(1)
                if not chunk:
                    break
                avail = getattr(out, "peek", lambda n: b"")(4096)
                if avail:
                    chunk += out.read(len(avail))
                chunk = chunk.replace(b"\n", b"\r\n").replace(b"\r\r\n", b"\r\n")
                self._loop.call_soon_threadsafe(self._emit_data, chunk)
        except Exception:
            pass
        self._loop.call_soon_threadsafe(self.finish)

    def on_read(self):
        try:
            data = os.read(self.fd, 65536)
        except BlockingIOError:
            return
        except OSError:
            data = b""
        if not data:
            return self.finish()
        self._emit_data(bytes(data))

    def finish(self):
        if not self.alive:
            return
        self.alive = False
        if os.name == "posix":
            try:
                self._loop.remove_reader(self.fd)
            except Exception:
                pass
            try:
                _, st = os.waitpid(self.pid, 0)
                self.code = os.waitstatus_to_exitcode(st)
            except Exception:
                self.code = 0
            try:
                os.close(self.fd)
            except Exception:
                pass
        else:
            if self._win_pty is not None:
                try:
                    self.code = getattr(self._win_pty, "exitstatus", 0) or 0
                except Exception:
                    self.code = 0
            elif self._win_proc is not None:
                try:
                    self.code = self._win_proc.poll()
                    if self.code is None:
                        self.code = 0
                except Exception:
                    self.code = 0
        for c in list(self.clients):
            c.send(json.dumps({"t": "exit", "code": self.code}))

    def write(self, b: bytes):
        if not self.alive:
            return
        if os.name == "posix":
            try:
                while b:
                    n = os.write(self.fd, b)
                    b = b[n:]
            except (BlockingIOError, OSError):
                pass
        elif self._win_pty is not None:
            try:
                self._win_pty.write(b.decode("utf-8", errors="replace"))
            except Exception:
                pass
        elif self._win_proc is not None and self._win_proc.stdin is not None:
            try:
                txt = b.replace(b"\r", b"\n")
                self._win_proc.stdin.write(txt)
                self._win_proc.stdin.flush()
            except Exception:
                pass

    def resize(self, cols: int, rows: int):
        if not self.alive:
            return
        r = max(2, min(rows, 500))
        c = max(2, min(cols, 500))
        if os.name == "posix":
            try:
                fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", r, c, 0, 0))
            except Exception:
                pass
        elif self._win_pty is not None:
            try:
                self._win_pty.setwinsize(r, c)
            except Exception:
                pass

    def cwd(self) -> str:
        if not self.alive:
            return ""
        if os.name == "posix":
            if IS_MACOS:
                try:
                    out = subprocess.check_output(["lsof", "-a", "-p", str(self.pid), "-d", "cwd", "-Fn"], text=True, timeout=1)
                    for ln in out.splitlines():
                        if ln.startswith("n"):
                            return ln[1:]
                except Exception:
                    return ""
            try:
                return os.readlink(f"/proc/{self.pid}/cwd")
            except Exception:
                return ""
        return str(HOME)

    def kill(self):
        if not self.alive:
            return
        if os.name == "posix":
            try:
                os.killpg(self.pid, signal.SIGHUP)
            except Exception:
                try:
                    os.kill(self.pid, signal.SIGHUP)
                except Exception:
                    pass
            self._loop.call_later(1.5, self._force)
        else:
            try:
                if self._win_pty is not None:
                    self._win_pty.terminate(force=True)
                elif self._win_proc is not None:
                    self._win_proc.terminate()
            except Exception:
                pass
            self.finish()

    def _force(self):
        if self.alive and os.name == "posix":
            try:
                os.kill(self.pid, signal.SIGKILL)
            except Exception:
                pass
            self.finish()

    def info(self):
        return {
            "id": self.id,
            "name": self.name,
            "alive": self.alive,
            "cwd": self.cwd(),
            "created": self.created,
            "clients": len(self.clients),
        }


TERMS = {}
TCOUNT = [0]


def next_term_name(owner: int, prefix: str = "bash") -> str:
    """Return the lowest available '<prefix> N' (N >= 1) among open terminals for owner."""
    used = {
        t.name.strip()
        for t in TERMS.values()
        if t.owner == owner and getattr(t, "name", None)
    }
    n = 1
    while f"{prefix} {n}" in used:
        n += 1
    return f"{prefix} {n}"
