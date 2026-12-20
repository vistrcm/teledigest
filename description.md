Пустой номер телефона при входе: сообщение и код выхода 2

An empty answer at the 'Phone number:' prompt, or an answer with no digits, crashes the run with a traceback and exit code 1.

Where: `login()` in `main.py:163-164` passes the answer to `client.send_code_request(phone)` with no check. Telethon's `parse_phone` turns such an answer into None, building `SendCodeRequest(None, ...)` raises TypeError before any network call, and `run()` at `main.py:365` catches only ConfigError, RPCError and EOFError. The login code (`main.py:167`) and the 2FA password (`main.py:173`) already have this guard from fetch#02; the phone number does not.

Criteria:

- In `login()`, an answer to 'Phone number:' that has no digit raises `ConfigError` with a clear message (for example 'empty phone number') before `send_code_request` is called. Do the check in `login()`, the same way as the two guards next to it; do not add TypeError to the catch in `run()`.
- The run then logs 'login failed: ...' and ends with exit code 2. No session is saved and no batch is written.
- A normal phone number (with '+', spaces or dashes) logs in as before.
- `pipenv run ruff check` is clean.

Test: in `tests/test_fetch.py`, next to `test_empty_login_code_is_exit_2`, add a test with the fake client and fake terminal, for an empty answer and for an answer with no digits (for example 'abc'): exit code 2, 'login failed' with the message in the log, the fake client's `send_code_request` was not called, and `data/sessions/user.session.age` does not exist. Run only: `pipenv run pytest tests/test_fetch.py -k phone`.

A Finding of the review after main of fetch#02.

Severity: low
Place: main.py:163

An empty answer at 'Phone number:', or one with no digits, crashes the run. Telethon's parse_phone turns it into None, send_code_request builds SendCodeRequest(None, ...), and building the request bytes raises TypeError before any network call. run() catches only ConfigError, RPCError and EOFError, so the run ends with a traceback and exit 1 instead of 'login failed: ...' and exit 2. Reproduced with the real Telethon 1.38.1 TelegramClient with only the connect stubbed, on both this commit and the base. No session is saved and the next run asks again, so nothing is lost. It is the same kind of fault as criterion 1, but the Ticket named only the login code and the 2FA password.