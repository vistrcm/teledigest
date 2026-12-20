# teledigest

Fetch unread messages of Telegram channels once, as an age-encrypted JSON Lines batch.

Each run logs in as your Telegram user account and, for each channel of `channels.txt`, reads
the messages above Telegram's read marker (or above the last id it returned, if higher), oldest
first, at most 200 per channel per run; a channel never read gives its newest 200. It writes
them to `data/messages/batch-NNNNNN.jsonl.age`, prints that path, marks each channel in the batch
as read in Telegram and exits. Read a batch with `age -d -i <key file> <batch file>`.

`dev.key.age` generated via `age-keygen | grep -v "^#" | age -R ~/.age.default.recipients.txt > dev.key.age`

set env vars:
```
export API_ID=$(passage telegram/app/dopgang/api_id)
export API_HASH=$(passage telegram/app/dopgang/api_hash)
export AGE_KEY=$(age -d -i ~/age.identities/age-yubikey-identity-eaba03b8-m1nano.txt dev.key.age)
```

copy `channels.example.txt` to `channels.txt` and list your channels.

can be started via `./run.sh`. The first run asks for the phone number, the login code and the
2FA password on the terminal and saves the session encrypted in `data/sessions/`.

Exit codes: 0 all channels fetched and marked, 1 a channel failed to fetch or to be marked as
read (the others are saved), 2 config or login error.

Tests: `pipenv run pytest`
