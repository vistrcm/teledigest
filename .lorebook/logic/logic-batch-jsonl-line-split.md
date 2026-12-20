```toml
key = "logic-batch-jsonl-line-split"
kind = "logic"
state = "active"
version = "v-37cbced2f2809ef9"
seq = 2
author = "worker:work"
human = false
adr = false
title = "Read teledigest batches by splitting on \\n only"
short = "Batch text may hold raw U+2028, U+2029, U+0085; never splitlines()"
at = 2026-12-20T03:19:21Z
```

Batches (data/messages/batch-NNNNNN.jsonl.age) are written with json.dumps(ensure_ascii=False), which escapes only characters below U+0020, quote and backslash. U+2028, U+2029 and U+0085 stay raw inside a text value; they occur in real Telegram posts. str.splitlines() also breaks on them and cuts a record in two (JSONDecodeError). Every reader of a batch must split on '\n' only, as JSON Lines defines: main.repair_state and the test helper records() do. Found by review of fetch#01.
