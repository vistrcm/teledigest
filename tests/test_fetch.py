"""Run-once fetcher against a fake Telegram client: no network, temporary data folder."""

import json
import logging
import os
import sys
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pyrage
import pytest
from telethon.crypto import AuthKey
from telethon.errors import (
    ChannelPrivateError,
    FloodWaitError,
    PasswordHashInvalidError,
    PhoneCodeInvalidError,
    SessionPasswordNeededError,
)
from telethon.sessions import StringSession
from telethon.tl import functions, types
from telethon import utils

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import main  # noqa: E402
from data import Storage  # noqa: E402

IDENTITY = pyrage.x25519.Identity.generate()
ENV = {"API_ID": "12345", "API_HASH": "hash", "AGE_KEY": str(IDENTITY)}
KEYS = {"channel", "channel_id", "message_id", "date", "author", "text", "media", "link"}
PHONE, CODE, PASSWORD = "+10000000000", "12345", "hunter2-PASSWORD-SECRET"
T0 = datetime(2026, 12, 1, tzinfo=timezone.utc)


class FakeTelegram:
    """The server side: channels with messages, issued sessions, failures to inject."""

    def __init__(self):
        self.channels: dict[int, types.Channel] = {}
        self.messages: dict[int, list] = {}
        self.sessions: set[str] = set()
        self.password: str | None = None
        self.fail: dict[int, Exception] = {}  # raised after the first message of the channel
        self.dialogs_error: Exception | None = None
        self.sign_ins: list[dict] = []
        self.code_requests: list[str] = []  # phone of each send_code_request
        self.markers: dict[int, int] = {}  # read_inbox_max_id per channel
        self.acks: list[tuple[int, int]] = []  # (channel id, max_id) of each mark-as-read
        self.ack_errors: list[Exception] = []  # raised by the next mark-as-read calls, in turn
        self.on_ack: Callable[[int, int], None] | None = None  # called before each mark-as-read

    def add_channel(self, channel_id: int, username: str | None) -> types.Channel:
        channel = types.Channel(
            id=channel_id, title=f"Channel {channel_id}", photo=types.ChatPhotoEmpty(),
            date=T0, username=username,
        )
        self.channels[channel_id] = channel
        self.messages[channel_id] = []
        return channel

    def post(self, channel_id: int, text: str = "", media=None, service: bool = False,
             post_author: str | None = None, sender: types.User | None = None):
        msgs = self.messages[channel_id]
        msg_id = len(msgs) + 1
        peer, date = types.PeerChannel(channel_id), T0 + timedelta(minutes=msg_id)
        if service:
            msg = types.MessageService(
                id=msg_id, peer_id=peer, date=date, action=types.MessageActionPinMessage()
            )
        else:
            msg = types.Message(
                id=msg_id, peer_id=peer, date=date, message=text, media=media,
                post_author=post_author, from_id=types.PeerUser(sender.id) if sender else None,
            )
            msg._sender = sender  # what Telethon fills in from the response's users
        msgs.append(msg)
        return msg

    def posts(self, channel_id: int, count: int) -> list[int]:
        return [self.post(channel_id, f"post {channel_id}-{i}").id for i in range(count)]

    def new_session(self) -> StringSession:
        session = StringSession()
        session.set_dc(2, "149.154.167.51", 443)
        session.auth_key = AuthKey(os.urandom(256))
        self.sessions.add(session.save())
        return session


class FakeClient:
    """Telethon client surface that `main` uses; the only write is mark-as-read."""

    def __init__(self, tg: FakeTelegram, session: StringSession):
        self.tg, self.session = tg, session
        self.connected = False
        self.dialogs_loaded = False

    async def connect(self):
        self.connected = True

    async def disconnect(self):
        self.connected = False

    async def is_user_authorized(self) -> bool:
        return self.session.save() in self.tg.sessions

    async def send_code_request(self, phone: str):
        self.tg.code_requests.append(phone)
        assert utils.parse_phone(phone) == utils.parse_phone(PHONE)

    async def sign_in(self, phone=None, code=None, *, password=None):
        self.tg.sign_ins.append({"phone": phone, "code": code, "password": password})
        if phone and not code and not password:
            return  # like Telethon: sends a new code, no error, not logged in
        if not code and not password:
            raise ValueError("You must provide a phone and a code the first time")
        if password is None and code != CODE:
            raise PhoneCodeInvalidError(request=None)
        if password is None and self.tg.password:
            raise SessionPasswordNeededError(request=None)
        if password is not None and password != self.tg.password:
            raise PasswordHashInvalidError(request=None)
        new = self.tg.new_session()
        self.session.set_dc(new.dc_id, new.server_address, new.port)
        self.session.auth_key = new.auth_key

    async def get_dialogs(self):
        if self.tg.dialogs_error:
            raise self.tg.dialogs_error
        self.dialogs_loaded = True
        return []

    async def get_entity(self, ref):
        """Like Telethon: a username resolves by itself, a numeric id only from seen dialogs."""
        for channel in self.tg.channels.values():
            if ref == channel.username:
                return channel
            if ref == types.PeerChannel(channel.id) and self.dialogs_loaded:
                return channel
        raise ValueError(f"Could not find the input entity for {ref!r}")

    async def __call__(self, request):
        """Only `GetPeerDialogsRequest`: the dialog of each channel with its read marker."""
        assert isinstance(request, functions.messages.GetPeerDialogsRequest)
        return SimpleNamespace(dialogs=[
            SimpleNamespace(read_inbox_max_id=self.tg.markers.get(peer.id, 0))
            for peer in request.peers
        ])

    async def send_read_acknowledge(self, entity, *, max_id: int):
        if self.tg.on_ack:
            self.tg.on_ack(entity.id, max_id)
        if self.tg.ack_errors:
            raise self.tg.ack_errors.pop(0)
        self.tg.acks.append((entity.id, max_id))
        self.tg.markers[entity.id] = max(self.tg.markers.get(entity.id, 0), max_id)

    async def iter_messages(self, entity, limit=None, *, min_id=0, reverse=False):
        assert self.connected
        msgs = sorted(
            (m for m in self.tg.messages[entity.id] if m.id > min_id),
            key=lambda m: m.id, reverse=not reverse,
        )
        for n, msg in enumerate(msgs[:limit]):
            if n == 1 and entity.id in self.tg.fail:
                raise self.tg.fail[entity.id]
            yield msg


class FakeTerminal(main.Terminal):
    """Answers login prompts and records them."""

    def __init__(self, tty: bool = True):
        self.asked: list[str] = []
        self.answers = {"Phone number: ": PHONE, "Login code: ": CODE}
        self.password = PASSWORD
        super().__init__(isatty=lambda: tty, input=self.answer, getpass=self.secret)

    def answer(self, prompt: str) -> str:
        assert self.isatty(), "asked for input with stdin not a terminal"
        self.asked.append(prompt)
        return self.answers[prompt]

    def secret(self, prompt: str) -> str:
        self.asked.append("getpass:" + prompt)
        return self.password


@pytest.fixture
def tg() -> FakeTelegram:
    tg = FakeTelegram()
    tg.add_channel(101, "public_one")
    tg.add_channel(202, None)
    return tg


@pytest.fixture
def home(tmp_path: Path) -> Path:
    (tmp_path / "channels.txt").write_text("# list\n@public_one\n\nhttps://t.me/c/202/1\n")
    return tmp_path


def save_session(home: Path, tg: FakeTelegram):
    import asyncio

    asyncio.run(Storage(home / "data", IDENTITY).save_session(tg.new_session().save()))


def run(home: Path, tg: FakeTelegram, terminal: main.Terminal | None = None) -> int:
    return main.main(
        make_client=lambda session, api_id, api_hash: FakeClient(tg, session),
        data_path=home / "data", channels_path=home / "channels.txt",
        terminal=terminal or FakeTerminal(tty=False), env=ENV,
    )


def batch(home: Path, n: int) -> Path:
    return home / "data" / "messages" / f"batch-{n:06d}.jsonl.age"


def records(path: Path) -> list[dict]:
    """Decrypt a batch and read it as JSON Lines: every line ends with "\\n", nothing else."""
    text = pyrage.decrypt(path.read_bytes(), [IDENTITY]).decode()
    assert text.endswith("\n")
    return [json.loads(line) for line in text[:-1].split("\n")]


def state(home: Path) -> dict:
    return json.loads(pyrage.decrypt((home / "data" / "state.json.age").read_bytes(), [IDENTITY]))


def ids(recs: list[dict], channel_id: int) -> list[int]:
    return [r["message_id"] for r in recs if r["channel_id"] == channel_id]


def test_two_runs_return_each_message_once(home, tg, capsys):
    save_session(home, tg)
    tg.posts(101, 3), tg.posts(202, 2)
    assert run(home, tg) == 0
    assert capsys.readouterr().out == f"{batch(home, 1)}\n"
    tg.posts(101, 2), tg.posts(202, 4)
    assert run(home, tg) == 0
    assert capsys.readouterr().out == f"{batch(home, 2)}\n"

    first, second = records(batch(home, 1)), records(batch(home, 2))
    assert ids(first, 101) == [1, 2, 3] and ids(second, 101) == [4, 5]
    assert ids(first, 202) == [1, 2] and ids(second, 202) == [3, 4, 5, 6]
    # grouped by channel in list order, oldest first
    assert [r["channel_id"] for r in second] == [101] * 2 + [202] * 4
    assert state(home) == {"batch": 2, "channels": {"101": 5, "202": 6}}


def test_first_run_returns_newest_cap_oldest_first(home, tg):
    save_session(home, tg)
    tg.posts(101, 210), tg.posts(202, 3)
    assert main.CAP == 200
    assert run(home, tg) == 0
    recs = records(batch(home, 1))
    assert ids(recs, 101) == list(range(11, 211))
    assert ids(recs, 202) == [1, 2, 3]
    tg.posts(101, 1)
    assert run(home, tg) == 0
    assert ids(records(batch(home, 2)), 101) == [211]


def test_no_new_messages_writes_nothing(home, tg, capsys):
    save_session(home, tg)
    tg.posts(101, 2)
    assert run(home, tg) == 0
    state_file = home / "data" / "state.json.age"
    before = state_file.read_bytes()
    capsys.readouterr()
    assert run(home, tg) == 0
    assert capsys.readouterr().out == ""
    assert not batch(home, 2).exists()
    assert state_file.read_bytes() == before


def test_crash_between_batch_and_state_is_repaired(home, tg):
    save_session(home, tg)
    tg.posts(101, 2), tg.posts(202, 2)
    assert run(home, tg) == 0
    state_file = home / "data" / "state.json.age"
    state_after_first = state_file.read_bytes()
    tg.posts(101, 3), tg.posts(202, 1)
    assert run(home, tg) == 0
    # the second run died after renaming batch 2 and before saving the state
    state_file.write_bytes(state_after_first)
    leftover = home / "data" / "messages" / "batch-000003.jsonl.age.tmp"
    leftover.write_bytes(b"half a batch")

    assert run(home, tg) == 0
    assert not leftover.exists()
    assert not batch(home, 3).exists()
    assert state(home) == {"batch": 2, "channels": {"101": 5, "202": 3}}
    tg.posts(202, 1)
    assert run(home, tg) == 0
    assert ids(records(batch(home, 3)), 202) == [4] and ids(records(batch(home, 3)), 101) == []


def test_crash_repair_reads_text_with_unicode_line_separators(home, tg):
    """json.dumps(ensure_ascii=False) keeps U+2028, U+2029 and U+0085 raw inside a line."""
    save_session(home, tg)
    tg.posts(101, 1)
    assert run(home, tg) == 0
    state_file = home / "data" / "state.json.age"
    state_after_first = state_file.read_bytes()
    text = "line\u2028separator\u2029paragraph\x85next line"
    tg.post(101, text)
    assert run(home, tg) == 0
    assert [r["text"] for r in records(batch(home, 2))] == [text]
    state_file.write_bytes(state_after_first)  # died after the batch rename, before the state

    assert run(home, tg) == 0
    assert state(home) == {"batch": 2, "channels": {"101": 2}}
    assert not batch(home, 3).exists()


@pytest.mark.parametrize("error", [
    ChannelPrivateError(request=None),
    FloodWaitError(request=None, capture=3600),
], ids=["plain", "flood"])
def test_failed_channel_keeps_its_id(home, tg, caplog, error):
    caplog.set_level(logging.INFO)
    save_session(home, tg)
    tg.posts(101, 2), tg.posts(202, 2)
    assert run(home, tg) == 0
    tg.posts(101, 3), tg.posts(202, 3)
    tg.fail[101] = error
    assert run(home, tg) == 1
    recs = records(batch(home, 2))
    assert ids(recs, 101) == [] and ids(recs, 202) == [3, 4, 5]
    assert state(home)["channels"] == {"101": 2, "202": 5}
    if isinstance(error, FloodWaitError):
        assert "wait 3600 seconds" in caplog.text

    del tg.fail[101]
    assert run(home, tg) == 0
    recs = records(batch(home, 3))
    assert ids(recs, 101) == [3, 4, 5] and ids(recs, 202) == []


def test_dialogs_failure_fails_only_numeric_channels(home, tg):
    save_session(home, tg)
    tg.posts(101, 1), tg.posts(202, 1)
    tg.dialogs_error = ConnectionError("network down")
    assert run(home, tg) == 1
    assert ids(records(batch(home, 1)), 101) == [1]
    assert state(home)["channels"] == {"101": 1}

    tg.dialogs_error = None
    assert run(home, tg) == 0
    recs = records(batch(home, 2))
    assert ids(recs, 101) == [] and ids(recs, 202) == [1]


def test_unknown_channel_fails_only_itself(home, tg):
    save_session(home, tg)
    (home / "channels.txt").write_text("@nobody\n@public_one\n")
    tg.posts(101, 1)
    assert run(home, tg) == 1
    assert ids(records(batch(home, 1)), 101) == [1]


def test_record_fields(home, tg):
    save_session(home, tg)
    photo = types.MessageMediaPhoto(photo=types.PhotoEmpty(id=1))
    pdf = types.MessageMediaDocument(document=types.Document(
        id=1, access_hash=0, file_reference=b"", date=T0, mime_type="application/pdf",
        size=10, dc_id=2, attributes=[types.DocumentAttributeFilename("report.pdf")],
    ))
    tg.post(101, "**bold** text", post_author="Ann")
    tg.post(101, "", media=photo)
    tg.post(202, "see file", media=pdf, sender=types.User(id=7, first_name="Bob", last_name="B"))
    assert run(home, tg) == 0
    recs = records(batch(home, 1))
    assert all(set(r) == KEYS for r in recs)
    assert recs[0] == {
        "channel": "public_one", "channel_id": 101, "message_id": 1,
        "date": "2026-12-01T00:01:00+00:00", "author": "Ann", "text": "**bold** text",
        "media": None, "link": "https://t.me/public_one/1",
    }
    assert recs[1]["media"] == "[PHOTO]" and recs[1]["text"] == "" and recs[1]["author"] is None
    assert recs[2] == {
        "channel": None, "channel_id": 202, "message_id": 1,
        "date": "2026-12-01T00:01:00+00:00", "author": "Bob B", "text": "see file",
        "media": "[FILE: report.pdf]", "link": "https://t.me/c/202/1",
    }


def test_service_and_empty_messages_are_skipped_but_passed(home, tg):
    save_session(home, tg)
    tg.post(101, "hello")
    tg.post(101, service=True)
    tg.post(101, "")
    assert run(home, tg) == 0
    assert ids(records(batch(home, 1)), 101) == [1]
    assert state(home)["channels"]["101"] == 3

    tg.post(101, service=True)
    assert run(home, tg) == 0
    assert not batch(home, 2).exists()
    assert state(home) == {"batch": 1, "channels": {"101": 4}}


def test_files_on_disk_are_encrypted(home, tg):
    save_session(home, tg)
    tg.post(101, "plain words that must not leak")
    assert run(home, tg) == 0
    for path in (batch(home, 1), home / "data" / "state.json.age"):
        raw = path.read_bytes()
        assert raw.startswith(b"age-encryption.org/v1")
        assert b"plain words" not in raw and b"public_one" not in raw


def test_login_then_reuse_session(home, tg):
    tg.posts(101, 2)
    terminal = FakeTerminal()
    assert run(home, tg, terminal) == 0
    assert terminal.asked == ["Phone number: ", "Login code: "]
    session_file = home / "data" / "sessions" / "user.session.age"
    assert session_file.read_bytes().startswith(b"age-encryption.org/v1")
    assert pyrage.decrypt(session_file.read_bytes(), [IDENTITY]).decode() in tg.sessions
    assert ids(records(batch(home, 1)), 101) == [1, 2]

    tg.posts(101, 1)
    again = FakeTerminal()
    assert run(home, tg, again) == 0
    assert again.asked == []
    assert len(tg.sign_ins) == 1
    assert ids(records(batch(home, 2)), 101) == [3]


def test_login_with_2fa_password_keeps_it_secret(home, tg, caplog, capsys):
    caplog.set_level(logging.DEBUG)
    tg.password = PASSWORD
    tg.posts(101, 1)
    terminal = FakeTerminal()
    assert run(home, tg, terminal) == 0
    assert terminal.asked == ["Phone number: ", "Login code: ", "getpass:2FA password: "]
    assert tg.sign_ins[-1]["password"] == PASSWORD
    out = capsys.readouterr()
    assert PASSWORD not in caplog.text + out.out + out.err
    for path in (home / "data").rglob("*"):
        if path.is_file():
            assert PASSWORD.encode() not in path.read_bytes()
            assert PASSWORD not in pyrage.decrypt(path.read_bytes(), [IDENTITY]).decode()


def test_wrong_login_code_is_exit_2(home, tg):
    terminal = FakeTerminal()
    terminal.answers["Login code: "] = "00000"
    assert run(home, tg, terminal) == 2
    assert not (home / "data" / "sessions" / "user.session.age").exists()


def test_empty_login_code_is_exit_2(home, tg, caplog):
    terminal = FakeTerminal()
    terminal.answers["Login code: "] = ""
    assert run(home, tg, terminal) == 2
    assert "login failed: empty login code" in caplog.text
    assert tg.sign_ins == []
    assert not (home / "data" / "sessions" / "user.session.age").exists()


@pytest.mark.parametrize("phone", ["", "  ", "abc", "+1-000 abc"])
def test_bad_phone_is_exit_2(home, tg, caplog, phone):
    terminal = FakeTerminal()
    terminal.answers["Phone number: "] = phone
    assert run(home, tg, terminal) == 2  # a TypeError from send_code_request would raise here
    assert "login failed: not a phone number" in caplog.text
    assert tg.code_requests == [] and tg.sign_ins == []
    assert not (home / "data" / "sessions" / "user.session.age").exists()
    assert not (home / "data" / "messages").exists()


def test_phone_with_plus_spaces_and_dashes_logs_in(home, tg):
    terminal = FakeTerminal()
    terminal.answers["Phone number: "] = "+1 000-000 0000"
    assert run(home, tg, terminal) == 0
    assert tg.code_requests == ["+1 000-000 0000"]
    assert (home / "data" / "sessions" / "user.session.age").exists()


def test_empty_2fa_login_password_is_exit_2(home, tg, caplog):
    tg.password = PASSWORD
    terminal = FakeTerminal()
    terminal.password = ""
    assert run(home, tg, terminal) == 2  # a ValueError from sign_in would raise here
    assert "login failed: empty 2FA password" in caplog.text
    assert [s["password"] for s in tg.sign_ins] == [None]
    assert not (home / "data" / "sessions" / "user.session.age").exists()


def test_state_from_another_key_is_exit_2_before_login(home, tg, caplog):
    state_file = home / "data" / "state.json.age"
    state_file.parent.mkdir(parents=True)
    other = pyrage.x25519.Identity.generate().to_public()
    state_file.write_bytes(pyrage.encrypt(b'{"batch": 3, "channels": {}}', [other]))
    before = state_file.read_bytes()
    tg.posts(101, 1)
    terminal = FakeTerminal()
    assert run(home, tg, terminal) == 2
    assert "cannot decrypt the saved state" in caplog.text
    assert terminal.asked == [] and tg.sign_ins == []
    assert state_file.read_bytes() == before
    assert not (home / "data" / "messages").exists()


def test_poll_and_webpage_labels():
    def label(media) -> str:
        return main.get_media_description(SimpleNamespace(media=media))

    def poll(question) -> types.MessageMediaPoll:
        return types.MessageMediaPoll(
            poll=types.Poll(id=1, question=question, answers=[]), results=types.PollResults()
        )

    def page(title) -> types.MessageMediaWebPage:
        return types.MessageMediaWebPage(webpage=types.WebPage(
            id=1, url="https://e.com", display_url="e.com", hash=0, title=title,
        ))

    assert label(poll(types.TextWithEntities(text="Who wins?", entities=[]))) == "[POLL: Who wins?]"
    assert label(poll("Who wins?")) == "[POLL: Who wins?]"
    assert label(page(None)) == "[WEBPAGE]"
    assert label(page("")) == "[WEBPAGE]"
    assert label(page("News")) == "[WEBPAGE: News]"
    assert label(types.MessageMediaWebPage(webpage=types.WebPageEmpty(id=1))) == "[WEBPAGE]"


def test_no_session_and_no_terminal_is_exit_2(home, tg):
    tg.posts(101, 1)
    assert run(home, tg, FakeTerminal(tty=False)) == 2
    assert not (home / "data" / "messages").exists()


@pytest.mark.parametrize("content", [None, "", "# only a comment\n\n"])
def test_missing_or_empty_channel_list_is_exit_2(home, tg, content):
    save_session(home, tg)
    channels = home / "channels.txt"
    channels.unlink()
    if content is not None:
        channels.write_text(content)
    assert run(home, tg) == 2


@pytest.mark.parametrize("missing", ["API_ID", "API_HASH", "AGE_KEY"])
def test_missing_env_is_exit_2(home, tg, missing):
    env = {k: v for k, v in ENV.items() if k != missing}
    assert main.main(data_path=home / "data", channels_path=home / "channels.txt", env=env) == 2


def test_openai_key_is_not_needed():
    assert main.read_env(ENV)[0] == 12345


@pytest.mark.parametrize("line, ref", [
    ("@name_1", "name_1"),
    ("https://t.me/name_1", "name_1"),
    ("t.me/name_1/42", "name_1"),
    ("https://t.me/c/1234567890/5", types.PeerChannel(1234567890)),
    ("1234567890", types.PeerChannel(1234567890)),
    ("-1001234567890", types.PeerChannel(1234567890)),
])
def test_parse_channel(line, ref):
    assert main.parse_channel(line) == ref


def test_parse_channel_rejects_junk():
    with pytest.raises(main.ConfigError):
        main.parse_channel("not a channel")


def test_real_client_is_made_in_the_loop_with_flood_threshold(home, monkeypatch):
    made = []

    async def no_network(self):
        made.append(self)
        raise ConnectionError("no network in tests")

    monkeypatch.setattr(main.TelegramClient, "connect", no_network)
    code = main.main(data_path=home / "data", channels_path=home / "channels.txt", env=ENV)
    assert code == 1
    assert main.FLOOD_SLEEP_THRESHOLD == 600
    assert made[0].flood_sleep_threshold == 600
