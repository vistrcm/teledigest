Отмечать прочитанным, когда маркер Telegram ниже сохранённого id

Failure: main.py:319 queues a channel for mark-as-read only `if records:`. Two cases stay unread in Telegram until a new message arrives. (1) An earlier run wrote the batch and the state, but marking failed (flood wait, network, crash; exit 1): the next run starts at the saved id, finds nothing new and marks nothing. The Spec says the next run 'marks them as read first'. (2) A channel whose only new items are service messages: the saved id moves (main.py:317-318) but the channel is never marked.

Fix: queue the channel for marking whenever Telegram's read marker is below the channel's last id, not only when the run produced records. `fetch_channel` (main.py:203) already reads the marker with `read_marker` and then drops it; return it or compare there, without a second GetPeerDialogs call. When the marker already equals the last id, make no mark call (criterion 7 and tests/test_read_marker.py:111 `test_second_run_with_nothing_new_marks_nothing` must stay green). Keep the order: marking happens only after the batch and the state are written.

Tests in tests/test_read_marker.py: (a) new test 'saved id above marker, nothing new': state has last id N, marker is below N, no new messages -> the run marks the channel up to N, writes no batch, exits 0. (b) tests/test_read_marker.py:156 `test_channel_with_only_service_messages_is_not_marked` asserts the old behaviour: reverse it, so a channel with only new service messages is marked up to its last id and gives no batch. (c) After tests/test_read_marker.py:136 `test_mark_failure_keeps_batch_and_is_exit_1`, a second run with nothing new marks the channel and exits 0.

Narrow test: pipenv run pytest tests/test_read_marker.py

A Finding of the review after main of readmark#01.

Severity: medium
Place: main.py:319

A channel is queued for mark-as-read only when the current run produced records for it. If an earlier run wrote the batch and state but marking failed (flood wait, network, crash; the run exits 1), the next run starts at the saved id, finds nothing new and marks nothing, so the channel stays unread in Telegram until a new message arrives. The Spec says the next run 'marks them as read first'. The same happens for a channel whose only new items are service messages: the saved id moves but the channel is never marked. Criterion 7 does not force this: there the marker already equals the saved id. Marking whenever the marker is below the channel's last id covers both cases and still makes no call when nothing is new. No test covers 'saved id above marker, nothing new'.