"""PTY terminal session management."""
import asyncio
import fcntl
import json
import os
import pty
import signal
import struct
import termios

from .config import HOME
from .db import now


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

        shell = os.environ.get("SHELL") or "/bin/bash"
        env = {k: v for k, v in os.environ.items() if not k.startswith("RDX_") and k not in ("VIRTUAL_ENV", "PYTHONPATH")}
        env.update(
            TERM="xterm-256color",
            COLORTERM="truecolor",
            LANG=env.get("LANG", "C.UTF-8"),
            HOME=str(HOME),
            PWD=str(HOME),
        )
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
        asyncio.get_event_loop().add_reader(fd, self.on_read)

    def on_read(self):
        try:
            data = os.read(self.fd, 65536)
        except BlockingIOError:
            return
        except OSError:
            data = b""
        if not data:
            return self.finish()
        self.buf += data
        if len(self.buf) > 400000:
            del self.buf[:len(self.buf) - 300000]
        for c in list(self.clients):
            c.send(bytes(data))

    def finish(self):
        if not self.alive:
            return
        self.alive = False
        try:
            asyncio.get_event_loop().remove_reader(self.fd)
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
        for c in list(self.clients):
            c.send(json.dumps({"t": "exit", "code": self.code}))

    def write(self, b: bytes):
        if not self.alive:
            return
        try:
            while b:
                n = os.write(self.fd, b)
                b = b[n:]
        except (BlockingIOError, OSError):
            pass

    def resize(self, cols: int, rows: int):
        if self.alive:
            try:
                fcntl.ioctl(
                    self.fd,
                    termios.TIOCSWINSZ,
                    struct.pack("HHHH", max(2, min(rows, 500)), max(2, min(cols, 500)), 0, 0),
                )
            except Exception:
                pass

    def cwd(self) -> str:
        try:
            return os.readlink(f"/proc/{self.pid}/cwd") if self.alive else ""
        except Exception:
            return ""

    def kill(self):
        if self.alive:
            try:
                os.killpg(self.pid, signal.SIGHUP)
            except Exception:
                try:
                    os.kill(self.pid, signal.SIGHUP)
                except Exception:
                    pass
            asyncio.get_event_loop().call_later(1.5, self._force)

    def _force(self):
        if self.alive:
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
