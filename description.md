Fetcher: unread by Telegram's read marker, mark as read after the batch

Change the fetcher that Ticket fetch#01 adds (run once, JSON Lines batch). Do not add a second fetch path; read that code first. Confirm the Telethon calls in the Telethon docs.

What changes:
- Per configured channel, read Telegram's read marker (`read_inbox_max_id` of the dialog). The start point is the larger of that marker and our saved last id for the channel. The saved id stays only as this floor (crash repair); it is saved as fetch#01 saves it, before marking as read.
- Fetch messages above the start point, oldest first.
- The limit of fetch#01 becomes a cap per channel per run, default 200. A longer backlog is taken oldest first. Only a channel with marker 0 and no saved id takes its newest messages up to the cap.
- After the batch file is safely written, for each channel that succeeded and has messages in the batch, mark as read up to the highest id written (`send_read_acknowledge(entity, max_id=...)`). A failed channel marks nothing. A run that dies before the batch is written marks nothing.
- A flood wait while marking is waited out and retried like in fetching. When marking still fails, report the channel and exit with an error code; the batch stays.
- Output format, channel list and run-once behaviour stay. Do not change the old digest flow in `main.py` beyond fetch#01.

Criteria (tests in `tests/test_read_marker.py`, fake Telegram client, no network, no real account; add pytest to dev-packages if fetch#01 did not):
- Marker 100, messages 98..105: batch has 101..105 oldest first; mark-as-read max id is 105.
- Mark-as-read is called after the batch file exists; when the batch write raises, it is not called.
- Two channels, one fails in fetching: no mark-as-read for the failed one, one for the other.
- Marker 100, saved id 105: only ids above 105 are returned; marked as read up to at least 105.
- Backlog above the cap: batch has the oldest `cap` messages, mark-as-read max id is the highest written; a second run returns the next ones with no gap and no repeat.
- Marker 0 and no saved id: batch has the newest `cap` messages; mark-as-read max id is the newest.
- A second run with nothing new writes no messages and makes no mark-as-read call.
- A flood wait on mark-as-read is waited out and retried.
- `pipenv run ruff check` is clean.
- «you check» [open: app] [cost: 5 min, marks messages as read in your real Telegram account] [check: person, writes to a real Telegram account] Run the fetcher twice: after run one the configured channels show no unread in your Telegram app, and run two returns no messages.

## Files

- `tests/test_read_marker.py`
- `Pipfile`
- `Pipfile.lock`