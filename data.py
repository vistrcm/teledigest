import asyncio
import json
import os
from pathlib import Path

import pyrage
from telethon.sessions import StringSession

TMP_SUFFIX = ".tmp"


class Storage:
    """Age-encrypted files under one data folder: session, fetch state and message batches.

    Every write goes to `<name>.tmp`, is synced and then renamed over `<name>`, so a crash
    leaves either the old file or the new one, never half of one.
    """

    def __init__(self, data_path: Path | str, identity: pyrage.x25519.Identity):
        self.data = Path(data_path)
        self.messages = self.data / "messages"
        self.sessions = self.data / "sessions"
        self.state_path = self.data / "state.json.age"
        self.identity = identity
        self.pubkey = identity.to_public()

    def sync_read_data(self, path: Path | str) -> str:
        with open(path, "rb") as fl:
            encrypted = fl.read()
            decrypted = pyrage.decrypt(encrypted, [self.identity])
            decoded = decrypted.decode("utf-8", errors="strict")
            return decoded

    async def read_data(self, path: Path | str) -> str:
        return await asyncio.to_thread(self.sync_read_data, path)

    async def write_data(self, path: Path | str, data: str) -> None:
        """Encrypt `data` and write it to `path` atomically (temporary file, sync, rename)."""

        def sync_write_data(path: Path, data: str):
            binary = data.encode("utf-8", errors="strict")
            encrypted = pyrage.encrypt(binary, [self.pubkey])
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + TMP_SUFFIX)
            with open(tmp, "wb") as fl:
                fl.write(encrypted)
                fl.flush()
                os.fsync(fl.fileno())
            os.replace(tmp, path)
            dir_fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)

        return await asyncio.to_thread(sync_write_data, Path(path), data)

    def remove_temp_files(self) -> None:
        """Remove `*.tmp` files a killed run left behind."""
        for folder in (self.data, self.messages, self.sessions):
            for tmp in folder.glob("*" + TMP_SUFFIX):
                tmp.unlink()

    def _session_path(self) -> Path:
        return self.sessions / "user.session.age"

    def get_session(self) -> StringSession:
        session_file = self._session_path()
        if not session_file.exists():
            return StringSession()
        return StringSession(self.sync_read_data(session_file))

    async def save_session(self, session: str) -> None:
        await self.write_data(self._session_path(), session)

    def batch_path(self, number: int) -> Path:
        return self.messages / f"batch-{number:06d}.jsonl.age"

    async def read_state(self) -> dict:
        """The fetch state: `{"batch": N, "channels": {"<channel id>": last id}}`."""
        if not self.state_path.exists():
            return {"batch": 0, "channels": {}}
        return json.loads(await self.read_data(self.state_path))

    async def write_state(self, state: dict) -> None:
        await self.write_data(self.state_path, json.dumps(state))
