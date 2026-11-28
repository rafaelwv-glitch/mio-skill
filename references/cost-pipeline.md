# Cost pipeline — five default savings (Unreleased, 2026-11-28)

Mio's default workflow spends as little generation as the engine allows without changing a single lock. Five parts: **(1)** short negatives + capped weights, **(2)** a cached style lock so only the scene varies, **(3)** coarse draft → one final render, **(4)** batched candidates, **(5)** seed pinning. Nothing here relaxes a Hard Limit, the NO-TEXT clause, a LOCK, QC, or the drift check.

**Honest framing.** In our measurements PixAI credits track *task* settings — model, mode, size, reference count and batch; prompt length, negative length and weights did not show up as a cost factor (not isolated in a dedicated test). So (1) and (2) save **re-rolls, tokens and your time**, not credits per image; (3) and (4) save **credits**. Where a number below says *measured*, it came from our own account on 2026-11-28 (not an official price list) and can change. Where it says *unverified*, we have not tested it — Mio says so instead of claiming it.

## 0. Engine facts this pipeline is built on

| Fact | PixAI Tsubaki.3 (`2024383379556065549`) | Haruka / Hoshino (SDXL) | Grok Imagine (GenerateImage) |
|---|---|---|---|
| Steps / CFG / sampler | **not settable** (v2 `sampling` is SDXL/SD1.5 only) | settable (Haruka default 28 · Euler a · CFG 5) | none |
| Weights `(x:1.2)` | not recognised on DiT NL prompts (Tsubaki.3 unverified) → reorder or repeat once | yes | none |
| Negative field | `negativePrompt` is sent; its effect on Tsubaki.3 is not documented by PixAI | yes | none (inline clause only) |
| Reference images | `contextImages` ≤ 3 media IDs, **no strength parameter**; a `style` preset overrides refs | strength settable (community ranges in `engines.md`) | `reference_image_paths`, re-attached every call, no server-side ref IDs |
| Modes | `lite · standard · pro · ultra` in the API schema; we have only used **pro** and **ultra** — others unverified for Tsubaki.3 | n/a | none |
| Sizes | 512–2496 per side, step 16 (`GET /v2/generation-model/{id}/size-config`); 4 MP cap in practice: 1728×2304 ultra accepted, 1872×2496 rejected | model presets | `aspect_ratio` only: 1:1 · 4:3 · 3:4 · 16:9 · 9:16 (observed: ignored when refs are attached → 16:9) |
| Batch | v2 `batchSize` is **1 or 4** only | same | **none** — one image per call, no `n` |
| Seed | v2 `seed` accepted; `outputs.seed` returned on the task (measured: equals the requested seed). One seed per **task** — a batch of 4 does not return four seeds | same | not exposed, not returned |
| Upscale | **no upscale/hires parameter on v2 `/image/create`** (checked in PixAI's v2 OpenAPI spec 2026-11-28). The older v1 task API has `parameters.upscale` (Hires Fix, longest side ≤ 2048, extra charge, model-limited) and `enableTile` — we have **not** tested either on Tsubaki.3 | Hires Fix via v1 / the site; or the local/Vast recipe below | none — a crop is the only post step |
| Media IDs | uploaded/generated media IDs can be reused as refs, but PixAI does not keep generated media forever → **validate before reuse** (`GET /v2/media/batch?ids=`), re-upload on failure | same | n/a |

## 1. Short negatives, capped weights

**Negative core** (PixAI/SDXL engines that have a negative field; ≤ 20 terms):
```
animal ears, kemonomimi, tail, child, loli, photorealistic, 3d render, bad anatomy, bad hands, extra fingers, missing fingers, extra limbs, text, watermark, signature, speech bubble, lowres, blurry
```
- `animal ears, kemonomimi, tail` are in **every** negative. The token `fox` is never written, positive or negative. Tags containing `girl` are fine where an engine needs them.
- A lock adds only its own measured exceptions (T3U-HOUSE below). A **drift negative** (e.g. `earrings`, `chalkboard`, `open shirt`) is added to the *scene delta* only after that drift was seen in a frame — not pre-emptively on every frame.
- Merge synonyms (`deformed hands`/`fused fingers` → `bad hands`; `semi-realistic`/`photo` → `photorealistic`). Never repeat a term that also sits in the positive prompt (a negative only suppresses what the positive does not say).
- The full bubble/text list in `no-text.md` §2 stays the **retry** list: use it when a bubble or text actually appeared. The first attempt uses the core.
- **Grok / any engine without a negative field:** keep the verbatim NO-TEXT clause plus one short clean-line "human ears, no animal ears, no tail, correct hands, five fingers, no extra limbs", and the lock's own "exactly N" counts. Drop any other "no X" sentence that nothing has triggered; do not name objects just to negate them.
- Untested claim: shorter negatives lower the re-roll rate. Check it once per canvas by comparing the first take against the old long list (one pair), then keep whichever drifts less.

**Weights.** Default is **no weights** (1.0). Emphasis only after a drift on that axis, one term per retry, ladder `1.1 → 1.2 → 1.3`, **hard cap 1.3** (de-emphasis down to 0.6 is allowed). Tag/SDXL engines only. DiT natural-language engines (Tsubaki, Grok): no weights — move the phrase earlier or state it once more as a plain sentence. LoRA weights keep their documented defaults (`lora-pixai.md`: 0.7 single, character ~0.8 + style ~0.5 stacked).

## 2. Style-lock cache

Printed LOCK blocks (SKILL §1) are copied verbatim into every prompt. The **lock file** makes that mechanical: it stores the frozen blocks once; a generation is `lock file + scene delta`.

- **Where:** any directory the project owns (default `mio-locks/<LOCK-ID>.lock.json` next to the art). **Never inside this skill folder or the public repo** — lock files hold character and ref data.
- **When:** written at lock approval (`lock=YES`) and on every approved lock edit (new `rev`, old rev kept in `history`). A lock is per character + canvas; one lock file per canvas holds several characters.
- **Contents** (`mio.lock/1`, JSON; tool: `tools/cost-pipeline/mio_lock.py`):
  - `canvas_style`, `style_block`, `light_block`, `ref_line`, `no_text_clause`, `clean_line` — verbatim text.
  - `characters[]`: `label` (`CHAR-A`…), `identity_colours`, `face`, `body`, `wardrobe{<outfit-state>}`.
  - `negative_core` + `negative_extra` (lock-level exceptions only).
  - `engine`, `params` (frozen: `modelVersionId`, `mode`, size, `promptHelper`), `draft` (the coarse-stage params).
  - `refs[]`: role (`style` / `identity`), local path, `sha1`, **`pixai_media_id`** + `uploaded` date — so refs are not re-uploaded; the tool re-checks the ID is live and re-uploads only if not.
  - `template`: the fixed prompt order with one `{SCENE}` slot, `{CHARACTERS}`, `{STYLE}` … (skeleton ①–⑥ order is unchanged).
  - `hash`: sha256 over the frozen fields. Printed under every frame as `lock=<ID>@<rev>#<hash6>`.
  - `pins[]`: seed pins (§5).
- **Scene delta** = only what varies: ② summary/crop/aspect, pose/action, ④ setting + light direction, ⑤ camera, the beat's `[WARDROBE]` state and `[ASSET]` blocks, drift negatives. Everything else comes from the file. *One change per retry* still applies: a retry changes one field of the delta.
- **Compose:** `mio_lock.py compose LOCK --scene delta.txt [--wardrobe NAME] [--draft]` prints the full prompt, negative, params and `prompt_sha256`; it refuses weights > 1.3, a missing mandatory negative, or the token `fox`.
- **Edit rule unchanged:** a lock changes only on user request; the file is bumped (`rev+1`), reprinted, and every later frame uses the new rev.
- **Honest limits:** the cache saves prompt rewriting and prevents paraphrase drift; it does **not** make PixAI hold a face — refs still max 3, no strength. Grok has no server-side refs: the lock stores ref **paths** and they are attached on every call.
- A lock can also be rebuilt from the printed LOCK blocks at any time; the file is a cache, the printed locks stay authoritative.

## 3. Coarse draft → one final render

Per slot (frame) on engines with tiers:

1. **Draft (coarse):** cheaper mode and/or smaller size, same aspect, same lock, batch of 4 where it exists (§4). Purpose: approve **composition, pose, camera, counts** — not final rendering.
2. **QC every draft** with the drift line (SKILL §6). Pick the best passing one, or say honestly that none passes and change one delta field.
3. **Final:** exactly **one** render of the approved shot at the final mode/size, same seed as the picked draft when the pick is pinned (§5), then the normal drift check. One take per final slot; if the final fails QC, the existing drift/overflag ladders apply (no blind re-roll).
4. **Post (only if the engine/route needs it):** upscale (below).

| Engine | Draft | Final | Notes |
|---|---|---|---|
| `TSUBAKI3` (PixAI) | `mode: pro`, 3:4 draft size (e.g. 1056×1408 — the size used in our house tests), batch 4 | `mode: ultra` 1728×2304, batch 1 | *Measured credits:* pro 1056×1408 = 4,200 (0 refs) · 5,100 (1 ref) · 6,000 (2 refs); ultra 1728×2304 with 2 refs = 11,000; pro **batch 4** at 1536×864, 0 refs = 7,200 (1,800/image). `lite`/`standard` drafts and Tsubaki Flash (PixAI's lowest-cost DiT) are **unverified** here — no measured price, mode support or ref support; try one and record the cost before relying on it. |
| `HARUKA` / `HOSHINO` (SDXL) | low-res batch (Vast/ComfyUI recipe: 4 low-res takes) | best take only → upscale + refine | Steps/CFG/sampler are settable here (28 · Euler a · CFG 5–6). |
| `GROK` | one cheap candidate set (parallel calls, §4) | **the pick is the final** — there is no second tier, no size parameter | No resolution control; nothing to upscale except by an outside tool. Saves by not re-rendering. |

**Credit math (measured numbers, Tsubaki.3, 2 refs):** exploring a shot to a keeper with 4 ultra takes ≈ 44,000. Pipeline with 4 pro drafts as singles at ≈ 5,100 + 1 ultra ≈ 31,400 (−29 %). With a batch-4 draft (cost with refs not yet measured; 0-ref batch was 7,200) the same plan is ≈ 7,200–20,400 + 11,000. **Break-even:** the draft stage pays only when, without it, you would have needed ≥ 2 ultra takes. If the first ultra take would have been accepted anyway, the pipeline costs *more* (draft + final). Mio uses it by default for new compositions and skips the draft when the shot is a straight repeat of an approved pinned composition.

**Honest limits of the draft:** pro and ultra are different sub-models and sizes; the final can differ in detail from the draft even with the same seed (not verified either way). A draft approves the shot, not the final pixels — the final gets full QC. With refs, **do not** use the draft's generated image as a reference for the final (anchor rule, SKILL §6).

**Upscale (where a route needs it).**
- **PixAI Tsubaki.3:** the ultra render is already 1728×2304 (≈ 4 MP cap). No upscale endpoint is known to work for it (v2 has none; v1 `upscale` untested on Tsubaki.3). Mio does not claim one.
- **SDXL / local / Vast route:** the existing recipe — 4x-AnimeSharp then ×0.5 (net 2×), ~0.35 denoise refine, FaceDetailer with the identity ref, hand pass — on the best take only. Output ~2432×1664 / 1664×2432 in the reference setup.
- **Box without a GPU (2026-11-28):** no Real-ESRGAN/AnimeSharp binary or weights installed (only Pillow + onnxruntime). Either run the Vast step, or install `realesrgan-ncnn-vulkan` / a CPU Real-ESRGAN anime model on request. A plain Lanczos resize is a resize, not an upscale; Mio labels it so.
- **Grok output:** no resolution control; optional outside upscale of the final; never upscale a frame that failed QC.

## 4. Batched candidates

- **PixAI v2:** `batchSize` ∈ {1, 4}. One task, one `outputs.seed`, up to 4 `mediaIds`. Used for the **draft stage only**; **final renders stay `batchSize: 1`** (one take per slot). *Measured:* pro 1536×864, no refs, batch 4 = 7,200 total vs. 4,200 for one pro 1056×1408 single — the per-image discount is large (pixel counts are within 12 %), but the same-size single-vs-batch pair was **not** measured; measure one before quoting a saving. Cost of batch 4 with refs: not measured. Batching also saves per-task warm-up/wait time.
- **Every batched candidate goes through QC** (drift line per image). Rejected candidates are kept in a `_discarded/` folder, not deleted; only the passing one(s) are shown, with an honest flaw line each.
- **Grok / GenerateImage:** the tool takes **one description → one image** (no `n`, no seed). "Variants" = several calls issued in parallel with the same lock + one differing delta field. There is **no warm-up amortisation** on this route; the saving is wall-clock only. Cap the set at what the user asked for (default 3–4 for a new composition, 1 for a repeat).
- A batch is for **composition candidates of one slot**, never a way to render several slots at once.

## 5. Seed pinning

When a draft or final lands well (passes QC and the user likes it), **pin** it: append to the lock's `pins[]`:

`pin id` · date · `engine` · `modelVersionId` · `mode` · `width×height` · `batchSize` + image index · **`seed`** (`outputs.seed`) · `seed_scope` (`task`) · `media_id` of the image · `ref_media_ids` · `prompt_sha256` · `negative_sha256` · `lock_hash` · scene note · `credits` · `verdict`.

- **Use:** a variation of the pinned shot = same lock, same seed, **one** changed delta field. Different-composition shots use the set's seed family (`SET LOCK` seed policy, `storyboard-consistency.md` §2).
- **Honest limits:** (a) PixAI returns **one seed per task**; in a batch of 4 the per-image seeds are not exposed, so pin = (task seed, index) and the reproducible unit is the **whole batch** re-run with the same seed/params. We have not verified that Tsubaki.3 reproduces an image from its seed, nor how much a changed prompt keeps the composition — the first pin of a canvas should be verified once with a cheap draft re-run before relying on it. (b) Refs/media can expire: `ref_media_ids` are re-validated, files are re-uploaded by `sha1`. (c) **Grok does not expose or return a seed**: a Grok pin stores prompt hash, ref paths and the output file path only (no seed); to vary a Grok pick, **edit the picked image** instead of re-rolling. (d) Pin the *image's* seed only for the engine/mode/size recorded — a seed from pro 1056×1408 does not transfer to ultra 1728×2304 as the same picture.

## 6. T3U-HOUSE on this pipeline

`T3U-HOUSE` (`engines.md`) is the first lock this pipeline was fitted to; nothing in the house look changes.
- **Final:** unchanged — ultra 1728×2304, batch 1, `promptHelper: disable`, R1+R2 style refs, seed family 28110101, ≈ 11,000 credits.
- **Draft:** `mode: pro`, 1056×1408 (3:4), batch 4, same refs, same lock. Style refs ride in **both** stages (no strength parameter, so the draft's style read can differ from ultra's — judge style only on the final).
- **Negative:** tightened (see `engines.md`): the core above + `young face, freckles, scars, steam, silhouette, mole, cheek mark, earrings`. Scene drifts seen in the house tests (button count, `chalkboard`, `open shirt`, steam) are fixed with a positive line in the scene delta first, a drift negative second.
- **Refs:** style refs are uploaded once; their media IDs live in the lock (`pixai_media_id`).
- **Tools:** `tools/cost-pipeline/` (`mio_lock.py`, `mio_pixai.py`) are optional helpers; the pipeline works by hand from the printed locks.
