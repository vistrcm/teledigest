README: short usage guide

Rewrite the existing `README.md` in place as a short usage guide in English, at most 90 lines. Only `README.md` changes: no code, no tests, no `CLAUDE.md`, no `channels.example.txt`. Every fact comes from the code (`main.py`, `data.py`, `channels.example.txt`, `Pipfile`); describe nothing the code does not do.

Parts, in this order, each a few lines:

1. What it does (one paragraph under the title): one run fetches the unread messages of the channels in `channels.txt`, writes one age-encrypted batch, prints its path, marks the channels as read, exits. Cap: 200 messages per channel per run, oldest first (`CAP` in `main.py`); a channel never read gives its newest 200.
2. `## Requirements`: Python 3.13, `pipenv`, the `age` CLI (to read batches), a Telegram user account.
3. `## Setup`: `pipenv install`; get `API_ID` and `API_HASH` at https://my.telegram.org; make an age key with `age-keygen`; `export` lines with placeholders for `API_ID`, `API_HASH`, `AGE_KEY` (the `AGE-SECRET-KEY-1...` line); copy `channels.example.txt` to `channels.txt` and list channels (`@name`, `t.me` link, or numeric id for a private channel). Keep one line about `dev.key.age`: it is the `AGE_KEY` identity encrypted to the owner's age recipients, and how it was made (the `age-keygen | ... | age -R ...` command of the current README). Remove the personal `passage` and YubiKey commands.
4. `## Run`: `./run.sh` or `pipenv run python main.py`. The first run asks for the phone number, the login code and the 2FA password on the terminal and saves the session encrypted in `data/sessions/`. Later runs need no terminal (cron is fine); with no saved session and no terminal the run ends with code 2. The batch path goes to stdout, logs go to stderr.
5. `## Read the output`: `age -d -i <key file> data/messages/batch-NNNNNN.jsonl.age` gives JSON Lines, one line per message with the fields `channel`, `channel_id`, `message_id`, `date`, `author`, `text`, `media`, `link` (see `main.py` lines 197-204).
6. `## Exit codes`: 0, 1, 2 with the meaning from the `main.py` docstring.
7. `## Development`: `pipenv install --dev`, `pipenv run pytest`, `pipenv run ruff check`.

One warning line: `data/` holds private messages and is in `.gitignore`; a lost `AGE_KEY` makes the saved session, state and batches unreadable.

Not described: `.env.json`, `mise.toml`, `.spruce/`, `.lorebook/`.

Criteria:
- `README.md` has at most 90 lines and the headings `## Setup`, `## Run`, `## Exit codes`.
- It names `pipenv install`, `my.telegram.org`, `age-keygen`, `API_ID`, `API_HASH`, `AGE_KEY`, `channels.example.txt`, `age -d -i`, and the eight record fields.
- It names `dev.key.age` and does not contain `dopgang` or `yubikey` (any letter case).
- It contains no real age secret key, phone number or channel name of the owner; the env values are placeholders.
- Each statement matches `main.py` and `data.py` (cap 200, exit codes 0/1/2, session in `data/sessions/`, batch name `batch-NNNNNN.jsonl.age`, stdout/stderr split). The Reviewer reads the diff for this.
- Only `README.md` changed.
- «you check» [open: file README.md] [check: person, access risk: the text is about the 2FA password and secret keys] The README holds no real password, API hash or age secret key, and it says the 2FA password is only typed on the terminal at the first run, never put in an env var or a file.
- «you check» [open: file README.md] [check: person, taste: only you can say the guide reads well and is short enough] The guide reads well.

## Files

- `README.md`