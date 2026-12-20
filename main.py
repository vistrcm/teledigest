"""Fetch unread messages of the channels in `channels.txt` once, as one age-encrypted JSON Lines
batch, then mark them as read in Telegram.

Unread is what lies above Telegram's read marker of the channel (or above our saved id, if that is
higher). Run: `pipenv run python main.py`. Prints the path of the new batch file on stdout; logs go
to stderr. Exit codes: 0 all channels fetched and marked, 1 at least one channel failed to fetch or
to be marked as read, 2 config or login error.
"""

import asyncio
import getpass
import json
import logging
import os
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timezone
from functools import partial
from pathlib import Path

import pyrage
from telethon import TelegramClient, utils
from telethon.errors import FloodWaitError, RPCError, SessionPasswordNeededError
from telethon.sessions import StringSession
from telethon.tl import functions, types

from data import Storage

logger = logging.getLogger(__name__)

CAP = 200  # most messages taken from one channel in one run; a longer backlog goes oldest first
FLOOD_SLEEP_THRESHOLD = 600  # seconds Telethon sleeps by itself on a FloodWait before failing
MARK_ATTEMPTS = 3  # tries of one mark-as-read call when Telegram asks to wait

LINK_RE = re.compile(r"(?:https?://)?t\.me/(?:c/(?P<id>\d+)|(?P<name>\w+))(?:/\d+)?/?")


class ConfigError(Exception):
    """Bad env, channel list or login: the run ends with exit code 2."""


def get_media_description(message):
    """Extract media information from a message."""
    if not message.media:
        return None

    if isinstance(message.media, types.MessageMediaPhoto):
        return "[PHOTO]"

    elif isinstance(message.media, types.MessageMediaDocument):
        doc = message.media.document
        file_name = None

        # Extract filename from attributes
        for attr in doc.attributes:
            if isinstance(attr, types.DocumentAttributeFilename):
                file_name = attr.file_name
                break

        # Check for video
        is_video = any(isinstance(attr, types.DocumentAttributeVideo) for attr in doc.attributes)
        if is_video:
            return f"[VIDEO{': ' + file_name if file_name else ''}]"

        # Check for audio
        is_audio = any(isinstance(attr, types.DocumentAttributeAudio) for attr in doc.attributes)
        if is_audio:
            return f"[AUDIO{': ' + file_name if file_name else ''}]"

        # Generic document
        return f"[FILE{': ' + file_name if file_name else ''}]"

    elif isinstance(message.media, types.MessageMediaGeo):
        return "[LOCATION]"

    elif isinstance(message.media, types.MessageMediaContact):
        return "[CONTACT]"

    elif isinstance(message.media, types.MessageMediaPoll):
        question = message.media.poll.question  # TextWithEntities since layer 178, str before
        return f"[POLL: {getattr(question, 'text', question)}]"

    elif isinstance(message.media, types.MessageMediaWebPage):
        title = getattr(message.media.webpage, "title", None)
        return f"[WEBPAGE{': ' + title if title else ''}]"

    return "[MEDIA]"


def ask(prompt: str) -> str:
    """Read one line from stdin, prompting on stderr so stdout carries only the batch path."""
    print(prompt, end="", file=sys.stderr, flush=True)
    line = sys.stdin.readline()
    if not line:
        raise EOFError("stdin closed")
    return line.strip()


@dataclass
class Terminal:
    """Where login asks the person; tests pass fakes."""

    isatty: Callable[[], bool] = lambda: sys.stdin.isatty()  # noqa: E731
    input: Callable[[str], str] = ask
    getpass: Callable[[str], str] = getpass.getpass


def read_env(env: dict) -> tuple[int, str, pyrage.x25519.Identity]:
    """`API_ID`, `API_HASH` and the age identity from `AGE_KEY`."""
    missing = [name for name in ("API_ID", "API_HASH", "AGE_KEY") if not env.get(name)]
    if missing:
        raise ConfigError(f"set env vars: {', '.join(missing)}")
    try:
        api_id = int(env["API_ID"])
    except ValueError:
        raise ConfigError("API_ID must be an integer") from None
    try:
        identity = pyrage.x25519.Identity.from_str(env["AGE_KEY"].strip())
    except pyrage.IdentityError:
        raise ConfigError("AGE_KEY is not an age identity (AGE-SECRET-KEY-1...)") from None
    return api_id, env["API_HASH"], identity


def parse_channel(line: str) -> str | types.PeerChannel:
    """`@name` or `t.me/name` gives the username; a numeric id or `t.me/c/<id>` a channel peer.

    A numeric id may be bare (`1234567890`, as in `t.me/c/` links) or marked (`-1001234567890`).
    """
    if line.startswith("@") and len(line) > 1:
        return line[1:]
    if line.lstrip("-").isdigit():
        return types.PeerChannel(utils.resolve_id(int(line))[0])
    match = LINK_RE.fullmatch(line)
    if not match:
        raise ConfigError(f"channels list: not @username, t.me link or numeric id: {line!r}")
    if match["id"]:
        return types.PeerChannel(int(match["id"]))
    return match["name"]


def read_channels(path: Path) -> list[str | types.PeerChannel]:
    """The channels of the list file, in order; empty lines and `#` comments are skipped."""
    if not path.exists():
        raise ConfigError(f"no channel list: {path} (see channels.example.txt)")
    lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines()]
    channels = [parse_channel(line) for line in lines if line and not line.startswith("#")]
    if not channels:
        raise ConfigError(f"channel list is empty: {path}")
    return channels


async def login(client, terminal: Terminal) -> bool:
    """Make sure the client is logged in; ask on the terminal if not. True when it logged in now.

    The 2FA password is read without echo, passed to Telegram and dropped: never logged or stored.
    """
    if await client.is_user_authorized():
        return False
    if not terminal.isatty():
        raise ConfigError("no saved session and stdin is not a terminal: run it once by hand")
    # Telethon turns a phone it cannot parse into None and then fails with a TypeError,
    # takes an empty code as "send a new code" and an empty password as a ValueError
    phone = terminal.input("Phone number: ")
    if utils.parse_phone(phone) is None:
        raise ConfigError("not a phone number")
    await client.send_code_request(phone)
    code = terminal.input("Login code: ")
    if not code:
        raise ConfigError("empty login code")
    try:
        await client.sign_in(phone, code=code)
    except SessionPasswordNeededError:
        password = terminal.getpass("2FA password: ")
        if not password:
            raise ConfigError("empty 2FA password") from None
        await client.sign_in(password=password)
    logger.info("logged in")
    return True


def author_of(message) -> str | None:
    """Post signature, or the name of the sender when the message has one apart from the chat."""
    if message.post_author:
        return message.post_author
    if message.from_id is None or message.sender is None:
        return None
    return utils.get_display_name(message.sender) or None


def to_record(channel: types.Channel, message) -> dict:
    """One JSON Lines record of a message."""
    username = channel.username
    link_base = f"https://t.me/{username}" if username else f"https://t.me/c/{channel.id}"
    return {
        "channel": username,
        "channel_id": channel.id,
        "message_id": message.id,
        "date": message.date.astimezone(timezone.utc).isoformat(),
        "author": author_of(message),
        "text": message.raw_text or "",
        "media": get_media_description(message),
        "link": f"{link_base}/{message.id}",
    }


async def read_marker(client, channel: types.Channel) -> int:
    """Telegram's read marker of the channel: the highest id read (0 when it is not a dialog)."""
    result = await client(functions.messages.GetPeerDialogsRequest(peers=[channel]))
    return max((d.read_inbox_max_id for d in result.dialogs), default=0)


async def fetch_channel(
    client, ref, last_ids: dict
) -> tuple[types.Channel, list[dict], int | None, int]:
    """Up to `CAP` unread messages of one channel, oldest first, in memory.

    Unread starts above the larger of Telegram's read marker and the id in `last_ids`; when both
    are missing the channel gives its newest `CAP` messages. Returns the channel, the records to
    write, the new last id (None: channel is empty) and the read marker. Service messages and
    messages with no text and no media give no record, but move the id.
    """
    channel = await client.get_entity(ref)
    last_id = last_ids.get(str(channel.id))
    marker = await read_marker(client, channel)
    start = max(marker, last_id or 0)
    if start:
        it = client.iter_messages(channel, limit=CAP, min_id=start, reverse=True)
        messages = [m async for m in it]
    else:
        messages = [m async for m in client.iter_messages(channel, limit=CAP)][::-1]
    records = [
        to_record(channel, m)
        for m in messages
        if not isinstance(m, types.MessageService) and (m.raw_text or m.media)
    ]
    new_last_id = max((m.id for m in messages), default=last_id)
    return channel, records, new_last_id, marker


async def repair_state(storage: Storage) -> dict:
    """Load the state; if the run before died between batch and state, finish its state save.

    The batch is split on "\\n" only: `splitlines()` also cuts on U+2028, U+2029 and U+0085,
    which `json.dumps(ensure_ascii=False)` leaves raw inside a message text.
    """
    storage.remove_temp_files()
    state = await storage.read_state()
    batch = storage.batch_path(state["batch"] + 1)
    if not batch.exists():
        return state
    logger.warning("state behind %s: repairing it from the batch", batch.name)
    text = await storage.read_data(batch)
    for record in (json.loads(line) for line in text.split("\n") if line):
        key = str(record["channel_id"])
        state["channels"][key] = max(state["channels"].get(key, 0), record["message_id"])
    state["batch"] += 1
    await storage.write_state(state)
    return state


async def load_dialogs(client, channels: list) -> None:
    """Load the dialogs when the list has numeric ids: Telethon resolves one only from an entity
    the client has seen. On failure the numeric channels fail by themselves; the others go on.
    """
    if not any(isinstance(ref, types.PeerChannel) for ref in channels):
        return
    try:
        await client.get_dialogs()
    except (RPCError, OSError) as e:
        logger.warning("cannot load dialogs, numeric channel ids may fail: %s", e)


async def mark_read(client, channel: types.Channel, max_id: int) -> None:
    """Mark the channel as read up to `max_id`; a FloodWait within the threshold is waited out."""
    for attempt in range(1, MARK_ATTEMPTS + 1):
        try:
            await client.send_read_acknowledge(channel, max_id=max_id)
            return
        except FloodWaitError as e:
            if attempt == MARK_ATTEMPTS or e.seconds > FLOOD_SLEEP_THRESHOLD:
                raise
            logger.warning("%s: Telegram asks to wait %d seconds to mark as read", channel.id,
                           e.seconds)
            await asyncio.sleep(e.seconds)


async def mark_all_read(client, to_mark: list[tuple[types.Channel, int]]) -> int:
    """Mark each channel as read up to its id. Returns how many channels failed."""
    failed = 0
    for channel, max_id in to_mark:
        try:
            await mark_read(client, channel, max_id)
        except FloodWaitError as e:
            logger.error("%s: not marked as read, Telegram asks to wait %d seconds",
                         channel.id, e.seconds)
            failed += 1
        except (RPCError, OSError) as e:
            logger.error("%s: not marked as read: %s", channel.id, e)
            failed += 1
    return failed


async def fetch_all(client, storage: Storage, channels: list, state: dict) -> int:
    """Fetch every channel, write one batch and then the state, then mark as read each channel
    whose read marker is below its last id. Returns the exit code.
    """
    await load_dialogs(client, channels)
    last_ids = dict(state["channels"])
    lines = []
    to_mark = []  # (channel, id to mark as read up to)
    failed = 0
    for ref in channels:
        name = ref if isinstance(ref, str) else ref.channel_id
        try:
            channel, records, last_id, marker = await fetch_channel(client, ref, last_ids)
        except FloodWaitError as e:
            logger.error("%s: failed, Telegram asks to wait %d seconds", name, e.seconds)
            failed += 1
            continue
        except (RPCError, ValueError, OSError) as e:
            logger.error("%s: failed: %s", name, e)
            failed += 1
            continue
        logger.info("%s: %d new messages", name, len(records))
        lines.extend(json.dumps(r, ensure_ascii=False) for r in records)
        if last_id is not None:
            last_ids[str(channel.id)] = last_id
        # Behind the last id also when nothing is new: an earlier run that failed to mark, or
        # service messages only. Up to the last id, so trailing service messages are marked too.
        if last_id is not None and marker < last_id:
            to_mark.append((channel, last_id))

    if lines:
        state["batch"] += 1
        batch = storage.batch_path(state["batch"])
        await storage.write_data(batch, "".join(line + "\n" for line in lines))
        print(batch)
    if last_ids != state["channels"]:  # moved ids, also past service messages only
        state["channels"] = last_ids
        await storage.write_state(state)
    failed += await mark_all_read(client, to_mark)
    return 1 if failed else 0


async def run(new_client: Callable, storage: Storage, channels: list, terminal: Terminal) -> int:
    """Load the state, connect, log in if needed, fetch. Returns the exit code.

    The state is loaded first, so a state that cannot be decrypted ends the run before the login.
    `new_client()` is called here because Telethon wants a running event loop to build a client.
    """
    try:
        state = await repair_state(storage)
    except pyrage.DecryptError:
        logger.error("cannot decrypt the saved state in %s with AGE_KEY", storage.data)
        return 2
    client = new_client()
    try:
        await client.connect()
    except OSError as e:
        logger.error("cannot connect to Telegram: %s", e)
        return 1
    try:
        try:
            if await login(client, terminal):
                await storage.save_session(client.session.save())
        except (ConfigError, RPCError, EOFError) as e:
            logger.error("login failed: %s", e)
            return 2
        return await fetch_all(client, storage, channels, state)
    finally:
        await client.disconnect()


def telegram_client(session: StringSession, api_id: int, api_hash: str) -> TelegramClient:
    """The real client; Telethon sleeps and retries by itself on FloodWaits up to the threshold."""
    return TelegramClient(session, api_id, api_hash, flood_sleep_threshold=FLOOD_SLEEP_THRESHOLD)


def main(
    make_client: Callable = telegram_client,
    data_path: Path | str = "data",
    channels_path: Path | str = "channels.txt",
    terminal: Terminal | None = None,
    env: dict | None = None,
) -> int:
    """Read config, run one fetch and return the exit code. Tests pass fakes for every argument.

    `make_client(session, api_id, api_hash)` builds the Telegram client.
    """
    logging.basicConfig(stream=sys.stderr, level=logging.INFO)
    try:
        api_id, api_hash, identity = read_env(os.environ if env is None else env)
        channels = read_channels(Path(channels_path))
        storage = Storage(data_path, identity)
        session = storage.get_session()
    except ConfigError as e:
        logger.error("%s", e)
        return 2
    except pyrage.DecryptError:
        logger.error("cannot decrypt the saved session with AGE_KEY")
        return 2
    new_client = partial(make_client, session, api_id, api_hash)
    return asyncio.run(run(new_client, storage, channels, terminal or Terminal()))


if __name__ == "__main__":
    sys.exit(main())
