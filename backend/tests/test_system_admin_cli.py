"""Exercise the actual password bootstrap in a PTY; secrets never enter argv/stdout."""

import asyncio
import errno
import os
import selectors
import subprocess
import sys
import time
from pathlib import Path

from sqlalchemy import func, select

from app.models.system_admin import SystemAdmin
from app.models.user import User

BACKEND = Path(__file__).parents[1]


def _read_until(master: int, marker: bytes, process: subprocess.Popen) -> bytes:
    output = bytearray()
    deadline = time.monotonic() + 15
    with selectors.DefaultSelector() as selector:
        selector.register(master, selectors.EVENT_READ)
        while time.monotonic() < deadline:
            if not selector.select(timeout=0.1):
                continue
            try:
                chunk = os.read(master, 8192)
            except OSError as exc:
                if exc.errno == errno.EIO:
                    break
                raise
            if not chunk:
                break
            output.extend(chunk)
            if marker in output:
                return bytes(output)
    raise AssertionError(f"CLI did not reach expected prompt; exit={process.poll()}")


def _bootstrap_in_terminal(password: str) -> bytes:
    master, slave = os.openpty()
    process = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import fcntl,termios,runpy; "
            "fcntl.ioctl(0,termios.TIOCSCTTY,0); "
            "runpy.run_path('scripts/manage_system_admin.py',run_name='__main__')",
        ],
        cwd=BACKEND,
        stdin=slave,
        stdout=slave,
        stderr=slave,
        start_new_session=True,
    )
    os.close(slave)
    output = bytearray()
    try:
        output.extend(_read_until(master, "символов): ".encode(), process))
        os.write(master, (password + "\n").encode())
        output.extend(_read_until(master, "Повторите пароль: ".encode(), process))
        os.write(master, (password + "\n").encode())
        output.extend(_read_until(master, "прежние сессии отозваны.".encode(), process))
        assert process.wait(timeout=10) == 0
        return bytes(output)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        os.close(master)


async def test_real_cli_creates_separate_root_and_never_echoes_password(db):
    password = "Synthetic-PTY-password-not-production!"
    output = await asyncio.to_thread(_bootstrap_in_terminal, password)
    assert password.encode() not in output
    root = await db.scalar(select(SystemAdmin))
    assert root.username == "root" and root.is_active
    assert root.password_hash.startswith("$argon2id$")
    assert await db.scalar(select(func.count()).select_from(User)) == 0
    result = await asyncio.to_thread(
        subprocess.run,
        [sys.executable, "scripts/manage_system_admin.py", "--disable"],
        cwd=BACKEND,
        capture_output=True,
        timeout=15,
    )
    assert result.returncode == 0
    await db.refresh(root)
    assert root.is_active is False
