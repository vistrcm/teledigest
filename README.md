# teledigest

Fetch the unread messages of your Telegram channels as one age-encrypted JSON Lines batch. One
run logs in as your Telegram user account, reads the unread messages of each channel in
`channels.txt` (above Telegram's read marker, or above the last id a run returned, if higher),
writes them to one batch file encrypted with `AGE_KEY`, prints its path, marks those channels as
read in Telegram and exits. It takes at most 200 messages per channel per run (`CAP` in
`main.py`), oldest first; the rest comes in the next runs. A channel never read gives its newest
200. A run with nothing new writes no batch and prints nothing.

> `data/` holds your private messages and is in `.gitignore`. A lost `AGE_KEY` makes the saved
> session, state and batches unreadable.

## Requirements

- Python 3.13 and `pipenv`
- the `age` CLI, to read the batches
- a Telegram user account

## Setup

```sh
pipenv install
age-keygen -pq=false -o key.txt   # your age identity; keep it safe
```

`AGE_KEY` must be a classic X25519 identity, `AGE-SECRET-KEY-1...`. Since age 1.4 the default is a
post-quantum `AGE-SECRET-KEY-PQ-1...`, which the run rejects (code 2). Before 1.4, drop `-pq=false`.

Get `API_ID` and `API_HASH` for an app at https://my.telegram.org, then set:

```sh
export API_ID=<your api id>
export API_HASH=<your api hash>
export AGE_KEY=<the AGE-SECRET-KEY-1... line of key.txt>
```

The owner keeps `AGE_KEY` in `dev.key.age`, the identity encrypted to their own age recipients, made
with `age-keygen -pq=false | grep -v "^#" | age -R ~/.age.default.recipients.txt > dev.key.age`.

Copy `channels.example.txt` to `channels.txt` and list your channels, one per line: `@name`, a
`t.me` link, or the numeric id of a private channel you are a member of (the number in its
`t.me/c/<id>/...` links, or `-100<id>`). Empty lines and `#` comments are skipped.

## Run

```sh
./run.sh            # or: pipenv run python main.py
```

The first run asks on the terminal for the phone number, the login code and the 2FA password,
and saves the session encrypted in `data/sessions/`. Type the 2FA password only there: it is
read without echo and never logged or stored, so never put it in an env var or a file.

Later runs need no terminal, so cron is fine. With no saved session and no terminal the run ends
with code 2. The path of the new batch goes to stdout, logs go to stderr.

## Read the output

```sh
age -d -i key.txt data/messages/batch-000001.jsonl.age
```

Batches are `data/messages/batch-NNNNNN.jsonl.age`, numbered from 1. `age -d -i <key file>`
gives JSON Lines, one line per message, with the fields:

- `channel`: username, `null` for a private channel
- `channel_id`, `message_id`
- `date`: ISO 8601 in UTC
- `author`: post signature or sender name, or `null`
- `text`: the message text, `""` when there is none
- `media`: a label such as `[PHOTO]`, `[VIDEO: name]`, `[POLL: question]`, or `null`
- `link`: `https://t.me/...` link to the message

## Exit codes

- `0`: all channels fetched and marked as read
- `1`: at least one channel failed to fetch or to be marked as read (the others are saved), or
  Telegram could not be reached
- `2`: config or login error (missing env var, bad `channels.txt`, failed login, a session or
  state that `AGE_KEY` cannot decrypt)

## Development

```sh
pipenv install --dev
pipenv run pytest
pipenv run ruff check
```
