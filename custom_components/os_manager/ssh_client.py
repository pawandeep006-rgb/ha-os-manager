"""AsyncSSH wrapper with clear error types and one reconnect attempt."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import asyncssh

from .const import (
    AUTH_KEY,
    AUTH_PASSWORD,
    CONF_AUTH_METHOD,
    CONF_HOST,
    CONF_KEY_PASSPHRASE,
    CONF_KEY_PATH,
    CONF_PASSWORD,
    CONF_PORT,
    CONF_USERNAME,
    DEFAULT_KEY_PATH,
    DEFAULT_PORT,
    DEFAULT_USERNAME,
)

COMMAND_TIMEOUT = 20.0


class OSManagerError(Exception):
    """Base error for OS Manager failures."""


class OSManagerConnectionError(OSManagerError):
    """SSH connection failed or dropped."""


class OSManagerAuthError(OSManagerError):
    """SSH authentication failed."""


class OSManagerCommandError(OSManagerError):
    """Remote command exited non-zero."""


class SSHClient:
    """Small persistent SSH client around asyncssh."""

    def __init__(
        self,
        *,
        host: str,
        port: int,
        username: str,
        auth_method: str,
        key_path: str | None = None,
        key_passphrase: str | None = None,
        password: str | None = None,
    ) -> None:
        self.host = host
        self.port = int(port)
        self.username = username
        self.auth_method = auth_method
        self.key_path = key_path
        self.key_passphrase = key_passphrase or None
        self.password = password or None
        self._conn: asyncssh.SSHClientConnection | None = None

    async def async_connect(self) -> None:
        """Open the SSH connection if it is not already open."""
        if self._conn is not None:
            return

        kwargs: dict[str, Any] = {
            "host": self.host,
            "port": self.port,
            "username": self.username,
            # Host key verification is intentionally disabled for local LAN
            # hosts whose keys are not pinned in HA; see the README security note.
            "known_hosts": None,
            "connect_timeout": 10,
            "login_timeout": 10,
            "keepalive_interval": 30,
        }
        if self.auth_method == AUTH_KEY:
            if not self.key_path:
                raise OSManagerAuthError("SSH key path is not configured")
            key = Path(self.key_path).expanduser()
            if not key.is_file():
                raise OSManagerAuthError(f"SSH key file not found: {key}")
            kwargs["client_keys"] = [str(key)]
            if self.key_passphrase:
                kwargs["passphrase"] = self.key_passphrase
        elif self.auth_method == AUTH_PASSWORD:
            if not self.password:
                raise OSManagerAuthError("SSH password is not configured")
            kwargs["client_keys"] = []
            kwargs["password"] = self.password
        else:
            raise OSManagerAuthError(f"Unsupported auth method: {self.auth_method}")

        try:
            self._conn = await asyncssh.connect(**kwargs)
        except asyncssh.PermissionDenied as err:
            raise OSManagerAuthError(str(err)) from err
        except (asyncssh.KeyImportError, FileNotFoundError) as err:
            raise OSManagerAuthError(str(err)) from err
        except (asyncssh.Error, OSError, TimeoutError) as err:
            raise OSManagerConnectionError(str(err)) from err

    async def async_run(
        self,
        command: str,
        *,
        check: bool = True,
        timeout: float = COMMAND_TIMEOUT,
        input_data: str | None = None,
    ) -> str:
        """Run a remote command and return stdout.

        When input_data is provided it is sent to the remote command's stdin.
        """
        last_error: Exception | None = None
        for attempt in range(2):
            try:
                await self.async_connect()
                assert self._conn is not None
                run_kwargs: dict[str, Any] = {
                    "check": False,
                    "timeout": timeout,
                }
                if input_data is not None:
                    run_kwargs["input"] = input_data.encode("utf-8")
                result = await self._conn.run(command, **run_kwargs)
            except (OSManagerAuthError, OSManagerCommandError):
                raise
            except OSManagerConnectionError as err:
                last_error = err
                self._conn = None
                if attempt == 0:
                    continue
                raise
            except (asyncio.TimeoutError, asyncssh.Error, OSError, TimeoutError) as err:
                last_error = OSManagerConnectionError(str(err))
                self._conn = None
                if attempt == 0:
                    continue
                raise last_error from err

            if result.exit_status != 0 and check:
                stderr = result.stderr or ""
                stdout = result.stdout or ""
                if isinstance(stderr, bytes):
                    stderr = stderr.decode("utf-8", "replace")
                if isinstance(stdout, bytes):
                    stdout = stdout.decode("utf-8", "replace")
                message = (
                    stderr.strip()
                    or stdout.strip()
                    or f"exit status {result.exit_status}"
                )
                raise OSManagerCommandError(
                    f"Remote command failed (exit {result.exit_status}): {message}"
                )
            out = result.stdout or ""
            if isinstance(out, bytes):
                out = out.decode("utf-8", "replace")
            return out

        raise last_error or OSManagerConnectionError("SSH command failed")

    async def async_close(self) -> None:
        """Close the SSH connection."""
        conn, self._conn = self._conn, None
        if conn is None:
            return
        try:
            conn.close()
            await asyncio.wait_for(conn.wait_closed(), timeout=5)
        except (asyncio.TimeoutError, asyncssh.Error, OSError, TimeoutError):
            pass


def create_ssh_client(config: Mapping[str, Any]) -> SSHClient:
    """Create an SSHClient from a merged config entry dictionary."""
    return SSHClient(
        host=str(config[CONF_HOST]),
        port=int(config.get(CONF_PORT, DEFAULT_PORT)),
        username=str(config.get(CONF_USERNAME, DEFAULT_USERNAME)),
        auth_method=str(config.get(CONF_AUTH_METHOD, AUTH_KEY)),
        key_path=str(config.get(CONF_KEY_PATH) or DEFAULT_KEY_PATH),
        key_passphrase=config.get(CONF_KEY_PASSPHRASE),
        password=config.get(CONF_PASSWORD),
    )