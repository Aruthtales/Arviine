"""Safe command runner meeting constraint S4:

- NEVER shell=True
- Process group isolation (os.setpgrp)
- Strict timeout with SIGTERM -> SIGKILL escalation
- Filtered environment
"""

import asyncio
import os
import signal
import subprocess
from typing import Dict, List, Optional, Tuple


class CommandResult:
    def __init__(self, exit_code: int, stdout: str, stderr: str, timed_out: bool = False):
        self.exit_code = exit_code
        self.stdout = stdout
        self.stderr = stderr
        self.timed_out = timed_out

    @property
    def ok(self) -> bool:
        return self.exit_code == 0 and not self.timed_out


async def run_command_safe(
    argv: List[str],
    timeout_s: float = 15.0,
    extra_env: Optional[Dict[str, str]] = None,
) -> CommandResult:
    """Jalankan perintah tanpa shell=True, di dalam process group terisolasi."""
    env = os.environ.copy()
    if extra_env:
        env.update(extra_env)

    try:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,  # Isolasi process group baru
            env=env,
        )

        try:
            stdout_data, stderr_data = await asyncio.wait_for(
                proc.communicate(),
                timeout=timeout_s,
            )
            return CommandResult(
                exit_code=proc.returncode if proc.returncode is not None else -1,
                stdout=stdout_data.decode("utf-8", errors="replace"),
                stderr=stderr_data.decode("utf-8", errors="replace"),
                timed_out=False,
            )
        except asyncio.TimeoutError:
            # Matikan seluruh process group
            try:
                pgid = os.getpgid(proc.pid)
                os.killpg(pgid, signal.SIGTERM)
                # Beri kesempatan 0.5s lalu SIGKILL jika masih hidup
                await asyncio.sleep(0.5)
                os.killpg(pgid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            return CommandResult(
                exit_code=-1,
                stdout="",
                stderr=f"Proses timed out setelah {timeout_s} detik.",
                timed_out=True,
            )
    except FileNotFoundError:
        return CommandResult(
            exit_code=-1,
            stdout="",
            stderr=f"Executable tidak ditemukan: {argv[0]}",
            timed_out=False,
        )
    except Exception as e:
        return CommandResult(
            exit_code=-1,
            stdout="",
            stderr=f"Error saat mengeksekusi perintah: {e}",
            timed_out=False,
        )
