"""Unread by Telegram's read marker, mark as read after the batch: fake client, no network."""

import asyncio
import logging
from pathlib import Path

import pytest
from telethon.errors import ChannelPrivateError, FloodWaitError

import test_fetch  # puts the repository root on sys.path, before `data` and `main`
from test_fetch import IDENTITY, batch, ids, records, run, save_session, state

import main  # noqa: E402
from data import Storage  # noqa: E402

tg, home = test_fetch.tg, test_fetch.home  # the fake Telegram and home folder fixtures


@pytest.fixture
def sleeps(monkeypatch) -> list[float]:
    """Seconds the run sleeps; the sleep itself returns at once."""
    slept = []
    real_sleep = asyncio.sleep

    async def fake_sleep(seconds, *args, **kwargs):
        slept.append(seconds)
        await real_sleep(0)

    monkeypatch.setattr(main.asyncio, "sleep", fake_sleep)
    return slept


def save_state(home: Path, channels: dict[str, int]):
    asyncio.run(Storage(home / "data", IDENTITY).write_state({"batch": 0, "channels": channels}))


def test_marker_is_the_start_point(home, tg):
    save_session(home, tg)
    tg.posts(101, 105)
    tg.markers[101] = 100
    assert run(home, tg) == 0
    assert ids(records(batch(home, 1)), 101) == [101, 102, 103, 104, 105]
    assert tg.acks == [(101, 105)]


def test_marked_as_read_only_after_the_batch_is_written(home, tg):
    save_session(home, tg)
    tg.posts(101, 3)
    seen = []
    tg.on_ack = lambda channel_id, max_id: seen.append(batch(home, 1).exists())
    assert run(home, tg) == 0
    assert seen == [True]


def test_batch_write_fails_marks_nothing(home, tg, monkeypatch):
    save_session(home, tg)
    tg.posts(101, 3)

    async def broken_write(self, path, data):
        raise OSError("disk full")

    monkeypatch.setattr(Storage, "write_data", broken_write)
    with pytest.raises(OSError):
        run(home, tg)
    assert tg.acks == []


def test_failed_channel_is_not_marked(home, tg):
    save_session(home, tg)
    tg.posts(101, 3), tg.posts(202, 4)
    tg.fail[101] = ChannelPrivateError(request=None)
    assert run(home, tg) == 1
    assert ids(records(batch(home, 1)), 202) == [1, 2, 3, 4]
    assert tg.acks == [(202, 4)]


def test_saved_id_above_marker_is_the_floor(home, tg):
    save_session(home, tg)
    save_state(home, {"101": 105})
    tg.posts(101, 108)
    tg.markers[101] = 100
    assert run(home, tg) == 0
    assert ids(records(batch(home, 1)), 101) == [106, 107, 108]
    assert tg.acks == [(101, 108)]
    assert state(home)["channels"]["101"] == 108


def test_backlog_above_cap_goes_oldest_first_without_gap(home, tg):
    save_session(home, tg)
    tg.posts(101, 100 + main.CAP + 50)
    tg.markers[101] = 100
    assert run(home, tg) == 0
    first = ids(records(batch(home, 1)), 101)
    assert first == list(range(101, 101 + main.CAP))
    assert tg.acks == [(101, 100 + main.CAP)]

    assert run(home, tg) == 0
    second = ids(records(batch(home, 2)), 101)
    assert second == list(range(101 + main.CAP, 151 + main.CAP))
    assert tg.acks[-1] == (101, 150 + main.CAP)


def test_no_marker_and_no_saved_id_takes_newest_cap(home, tg):
    save_session(home, tg)
    tg.posts(101, main.CAP + 50)
    assert run(home, tg) == 0
    assert ids(records(batch(home, 1)), 101) == list(range(51, 51 + main.CAP))
    assert tg.acks == [(101, 50 + main.CAP)]


def test_second_run_with_nothing_new_marks_nothing(home, tg, capsys):
    save_session(home, tg)
    tg.posts(101, 3)
    assert run(home, tg) == 0
    capsys.readouterr()
    assert run(home, tg) == 0
    assert capsys.readouterr().out == ""
    assert not batch(home, 2).exists()
    assert tg.acks == [(101, 3)]


def test_saved_id_above_marker_with_nothing_new_is_marked(home, tg, capsys):
    save_session(home, tg)
    save_state(home, {"101": 105})
    tg.posts(101, 105)
    tg.markers[101] = 100
    assert run(home, tg) == 0
    assert capsys.readouterr().out == ""
    assert not batch(home, 1).exists()
    assert tg.acks == [(101, 105)]


def test_flood_wait_on_mark_is_waited_out(home, tg, sleeps):
    save_session(home, tg)
    tg.posts(101, 3)
    tg.ack_errors = [FloodWaitError(request=None, capture=30)]
    assert run(home, tg) == 0
    assert sleeps == [30]
    assert tg.acks == [(101, 3)]


@pytest.mark.parametrize("errors", [
    [FloodWaitError(request=None, capture=3600)],
    [FloodWaitError(request=None, capture=30)] * main.MARK_ATTEMPTS,
    [ChannelPrivateError(request=None)],
], ids=["long-flood", "flood-every-time", "rpc-error"])
def test_mark_failure_keeps_batch_and_is_exit_1(home, tg, sleeps, caplog, errors):
    save_session(home, tg)
    tg.posts(101, 3), tg.posts(202, 2)
    tg.ack_errors = list(errors)
    assert run(home, tg) == 1
    assert ids(records(batch(home, 1)), 101) == [1, 2, 3]
    assert state(home)["channels"] == {"101": 3, "202": 2}
    assert tg.acks == [(202, 2)]
    assert "101: not marked as read" in caplog.text

    assert run(home, tg) == 0
    assert not batch(home, 2).exists()
    assert tg.acks == [(202, 2), (101, 3)]


def test_trailing_service_message_is_marked_too(home, tg):
    save_session(home, tg)
    tg.post(101, "hello")
    tg.post(101, service=True)
    assert run(home, tg) == 0
    assert ids(records(batch(home, 1)), 101) == [1]
    assert tg.acks == [(101, 2)]


def test_channel_with_only_service_messages_is_marked(home, tg):
    save_session(home, tg)
    tg.post(101, service=True)
    assert run(home, tg) == 0
    assert not batch(home, 1).exists()
    assert tg.acks == [(101, 1)]


@pytest.fixture(autouse=True)
def log_level(caplog):
    caplog.set_level(logging.INFO)
