```toml
key = "logic-test-fakes-shared"
kind = "logic"
state = "active"
version = "v-10ed23b0c3faed7f"
seq = 2
author = "worker:work"
human = false
adr = false
title = "teledigest tests share one fake Telegram"
short = "tests/test_fetch.py holds FakeTelegram/FakeClient and the tg/home fixtures; other test files import them"
at = 2026-12-20T03:23:17Z
```

FakeTelegram and FakeClient in tests/test_fetch.py model the server: messages, read markers (tg.markers), mark-as-read calls (tg.acks), injected errors (tg.fail on fetch, tg.ack_errors on marking) and tg.on_ack to observe the moment of marking. send_read_acknowledge moves the fake marker, so a second run sees it like the real server. tests/test_read_marker.py imports them and binds the fixtures with 'tg, home = test_fetch.tg, test_fetch.home' (a 'from test_fetch import tg' trips ruff F811 on every test parameter). Import test_fetch first: it puts the repository root on sys.path for 'main' and 'data'.
