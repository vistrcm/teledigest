```toml
key = "logic-telethon-pitfalls"
kind = "logic"
state = "active"
version = "v-db9226b283c85ffc"
seq = 2
author = "worker:work"
human = false
adr = false
title = "Telethon pitfalls in teledigest's fetcher"
short = "start() prints to stdout; client needs a running loop; numeric ids need dialogs"
at = 2026-12-20T03:15:52Z
```

Found while writing fetch#01; each one broke a criterion or a test. 1. TelegramClient.start() prints 'Signed in successfully as ...' to stdout, and stdout must carry only the batch path. main.login() therefore calls send_code_request, sign_in(phone, code) and, on SessionPasswordNeededError, sign_in(password=...) itself. 2. TelegramClient(...) calls asyncio get_event_loop() in __init__, so it must be built inside asyncio.run: main() passes a factory (functools.partial) and run() builds the client. 3. get_entity(PeerChannel(id)) resolves only an entity the client has already seen; StringSession keeps no entity cache between runs. When channels.txt has numeric ids, load_dialogs() calls client.get_dialogs() first, and a failure there is logged so the @username channels still go on. 4. Message.text is None without a client (it renders markdown through the client); the JSON 'text' uses raw_text.
