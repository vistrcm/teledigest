Rewrite main.py as a run-once fetcher of new channel messages to an encrypted JSON Lines batch

Rewrite `main.py` (entry point) and `data.py` (storage) so that `pipenv run python main.py` runs once: it logs in as a Telegram user account with Telethon, gets every message newer than the last id this app returned for each channel of `channels.txt`, writes them as one age-encrypted JSON Lines batch file and exits. No summary, no OpenAI, no process that stays running. Python 3.13, pipenv, as now.

Reuse from the current code: `get_media_description` in `main.py`; `Storage.sync_read_data`, `write_data`, `get_session`, `save_session` in `data.py`; the env loading of `API_ID`, `API_HASH`, `AGE_KEY`. Remove: `summary`, `system_prompt`, `messages2text`, `print_wrapped`, `get_dialogs`, `process_entity`, `Storage.write_message`, `get_last_known_msg`, `write_last_known_msg`, `download_and_encrypt_media`, `decrypt_media`, every `mark_read` call, and the `openai` package from `Pipfile` and `Pipfile.lock`. Today `main.py` reads env and connects at import time: move all of it under `main()` so that importing `main` does nothing, and let tests pass in a fake client, a temporary data folder, a temporary channel list path and fake terminal input.

Criteria:

- 'Unread' is every message with an id greater than the last id this app returned for that channel. A run only reads from Telegram: it never marks messages read and never writes to the account.
- State is `data/state.json.age` (age-encrypted JSON): the last batch number N and the last id per channel, keyed by the numeric channel id.
- The first run for a channel returns its newest 50 messages (constant `FIRST_RUN_LIMIT = 50` in `main.py`), oldest first, and saves the last id.
- Each run with new messages writes one file `data/messages/batch-<N+1>.jsonl.age` (number padded to six digits, for example `batch-000001.jsonl.age`), encrypted with the public key derived from the `AGE_KEY` identity (as `Storage` does now), so `age -d -i <key file> <batch file>` gives plain JSON Lines. The run prints the path of the new file on stdout; logs go to stderr.
- One line per message, UTF-8 JSON, exactly these keys in every line: `channel` (public username, or null for a private channel), `channel_id` (numeric), `message_id`, `date` (ISO 8601 in UTC), `author` (post signature or sender's name, or null), `text` (plain text without markup, may be empty), `media` (the label from `get_media_description`, or null), `link` (`https://t.me/<username>/<id>`, or `https://t.me/c/<channel_id>/<id>` for a private channel).
- Lines are grouped by channel in the order of the list, oldest message first. Service messages (joins, pins) and messages with no text and no media are not written, but the saved id moves past them.
- The channel list is `channels.txt` in the Repository root: one channel per line as `@username`, a `t.me` link or a numeric id; empty lines and lines starting with `#` are skipped. Add `channels.txt` to `.gitignore` and commit `channels.example.txt`. A missing or empty list ends the run with exit code 2 and a message.
- Login: with no saved session the run asks on the terminal for the phone number, the login code and, when the account has one, the 2FA password (read without echo), then saves the session age-encrypted in `data/sessions/user.session.age` through `Storage` (change `Storage._session_path` from `test.session.age`). Later runs reuse it and ask nothing. With no saved session and stdin not a terminal the run ends with exit code 2 and a message; it does not hang. The 2FA password is never logged and never written to disk.
- Env: `API_ID`, `API_HASH`, `AGE_KEY` are needed; `OPENAI_API_KEY` is not. A missing one is exit code 2. Remove `OPENAI_API_KEY` from the env block of `README.md`.
- Crash repair: at start, if `batch-<N+1>` already exists (the last run died after writing it and before saving the state), the run reads that file, moves each channel's id to the largest id in it, sets the batch number to N+1 and saves the state. Leftover temporary files are removed.
- Each channel is fetched whole into memory. A channel that fails (network error, no access, `FloodWaitError` above the limit) adds nothing to the batch and keeps its old id; the other channels go on.
- The batch is written to a temporary file, synced and renamed to `batch-<N+1>`; only then the state is written the same way (temporary file, sync, rename). No new messages means no batch file and no state change.
- The client is made with `flood_sleep_threshold=600` (a constant in `main.py`), so Telethon sleeps and retries by itself for waits up to 10 minutes; a longer wait fails only that channel and the log says how many seconds Telegram asked to wait.
- Exit codes: 0 when every channel was fetched (also with zero new messages), 1 when at least one channel failed (the others are saved), 2 for a config or login error.
- Not done: no media download, no report of edits or deletes, no album grouping, no setting for the first-run limit or the flood limit. `.env.json`, `dev.key.age`, `CLAUDE.md` and `.spruce/` are not changed. Old files under `data/` are not read and not removed.
- Code style follows `CLAUDE.md`: type hints, docstrings for non-trivial functions, specific exceptions, lines up to 100 characters; `pipenv run ruff check` is clean.

Tests: add `pytest` to the dev packages (update `Pipfile.lock`) and write `tests/test_fetch.py` with a fake Telegram client (no network) and a temporary data folder. It covers:

- Two runs in a row: the second returns only messages newer than the first; no id is in both batches and none is skipped.
- The first run for a channel returns at most 50 messages, oldest first.
- A run with no new messages writes no batch file and leaves the state as it was.
- A crash after the batch rename and before the state save: the next run repairs the state from the batch and returns no message of that batch again.
- One channel fails, once with a plain error and once with a `FloodWaitError` above the limit: its id does not move, the other channels are in the batch, the exit code is 1; the next run returns the failed channel's messages.
- Each line of a decrypted batch is JSON with exactly the eight keys; the link has the public form and the private `t.me/c/` form; the media label is right for a photo and for a named file.
- Service messages and empty messages are not written, and the saved id moves past them.
- The batch and state files on disk are age-encrypted: their raw bytes do not hold the message text.
- Login with the fake client and a fake terminal: with no saved session the run asks for the phone and the code, writes `data/sessions/user.session.age` (encrypted) and writes a batch; the second run asks for nothing, reuses the session and returns only newer messages.
- Login when the fake client asks for a 2FA password: the run asks for it once through a no-echo prompt (`getpass`), and the password text is in no log line, not on stdout and in no file under the data folder.
- A missing or empty `channels.txt` gives exit code 2; no saved session with stdin not a terminal gives exit code 2 and does not wait for input.

- «you check» [check: person, access risk: the login code comes to the phone in hand, the 2FA password of the real account is typed by hand, and the login adds a new session to the real Telegram account] [open: app] [cost: 10 min, logs in a real Telegram account] Telegram accepts the login with the real phone number, the code from the phone and the 2FA password.

## Files

- `main.py`
- `data.py`
- `tests/test_fetch.py`
- `Pipfile`
- `Pipfile.lock`
- `.gitignore`
- `channels.example.txt`
- `README.md`