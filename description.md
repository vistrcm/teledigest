Скрыть key.txt от git

Failure: README.md:24 tells the user to run `age-keygen -o key.txt` in the repo folder, and README.md:58 reads the key from there. `.gitignore` lists only `.idea`, `data/` and `channels.txt`, so `git check-ignore key.txt` exits 1. A `git add .` or `git add -A` would commit the plaintext age identity that decrypts the saved session, state and batches.

Fix: add a `key.txt` line to `.gitignore`, with a short comment in the style of the lines already there (for example `# your age identity, never commit`). This Ticket may touch `.gitignore`. Do not change the README flow: the key stays in the repo folder and lines 24 and 58 stay valid. Do not ignore `dev.key.age`: it is the encrypted identity and is meant to be tracked.

Criteria:
1. `git check-ignore key.txt` exits 0 and prints `key.txt`.
2. `git check-ignore dev.key.age` exits 1.
3. No other file changes.

Narrow test: `git check-ignore -v key.txt` (expect exit 0, source `.gitignore`).

A Finding of the review after main of readme#01.

Severity: low
Place: README.md:24

Setup makes key.txt in the repo folder (same block as pipenv install; the read step on line 58 uses it from there). .gitignore lists only .idea, data/ and channels.txt, and git check-ignore confirms key.txt is not ignored, so a 'git add .' or 'git add -A' would commit the plaintext identity that decrypts the saved session, state and batches. age-keygen creates the file with mode 600, so only the git path is open. Fix: make the key outside the repo in the README, or add key.txt to .gitignore in a ticket allowed to touch that file.