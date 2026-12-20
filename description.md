Setup makes an age key the program rejects

Follow-up of readme#01 after its review in main (commit 851b8826696982c319858801a62762cd150dea38).

Criteria:
1. Fixed: [high] README.md:24 — With age 1.4.0 (installed on this machine), plain 'age-keygen -o key.txt' writes a post-quantum identity, AGE-SECRET-KEY-PQ-1..., so key.txt has no AGE-SECRET-KEY-1... line for line 32 to point at. read_env parses AGE_KEY only with pyrage.x25519.Identity.from_str (main.py:120-122), so a first-time user who follows Setup gets 'AGE_KEY is not an age identity' and exit 2 on every run. Reproduced: the default key is rejected; 'age-keygen -pq=false' gives a classic key that read_env accepts, and 'age -d -i' with it decrypts a batch written by Storage. The dev.key.age command on line 36 would also make a post-quantum key if rerun today. A README-only fix: ask for a classic X25519 key (age-keygen -pq=false on age 1.4).