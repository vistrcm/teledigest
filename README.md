# teledigest

Fetch new messages of Telegram channels once, as an age-encrypted JSON Lines batch.

Each run logs in as your Telegram user account, reads every message newer than the last one
it returned for each channel of `channels.txt` (the newest 50 the first time), writes them to
`data/messages/batch-NNNNNN.jsonl.age`, prints that path and exits. It only reads: nothing is
marked read. Read a batch with `age -d -i <key file> <batch file>`.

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

Exit codes: 0 all channels fetched, 1 a channel failed (the others are saved), 2 config or
login error.

Tests: `pipenv run pytest`
