# cost-pipeline (optional helpers)

Helpers for `references/cost-pipeline.md`. The pipeline works by hand from printed LOCK blocks; these just make the cache mechanical.

- `mio_lock.py` — offline, stdlib: `init` a lock file, `check`, `compose` (lock + scene delta → prompt, tight negative, params; refuses emphasis > 1.3, a missing `animal ears, kemonomimi, tail` negative, or the token `fox`), `pin` (record a good result's seed/IDs/hashes).
- `mio_pixai.py` — PixAI v2: `task` (read-only), `submit` (draft = lock's `draft` params, batch 4; final = batch 1; reuses stored media IDs, re-uploads only expired refs; `--dry-run` spends nothing). **`submit` spends credits.** Key from env `PIXAI_API_KEY`, never printed. Needs Pillow.

Keep lock files and outputs **outside** this folder / the public repo (character and ref data).

```
python3 mio_lock.py init ../../../mio-locks/CAFE-01.lock.json --id CAFE-01
python3 mio_lock.py compose CAFE-01.lock.json --scene scene.txt --draft
python3 mio_pixai.py submit CAFE-01.lock.json --scene scene.txt --tag S1 --draft --dry-run
python3 mio_lock.py pin CAFE-01.lock.json --meta S1-meta.json --index 2 --note "pose + camera good"
```
