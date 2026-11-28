#!/usr/bin/env python3
"""Mio style-lock cache (mio.lock/1) — stdlib only.

  mio_lock.py init  LOCK.json --id CAFE-01 [--engine TSUBAKI3]   write a skeleton to fill in
  mio_lock.py check LOCK.json                                    validate + print hash
  mio_lock.py compose LOCK.json --scene delta.txt [--draft] [--wardrobe CHAR-A=outfit-1]
                      [--neg-extra "a, b"] [--seed N]            print prompt/negative/params (JSON)
  mio_lock.py pin   LOCK.json --meta TAG-meta.json [--index N] [--note TEXT] [--verdict TEXT]
                                                                 record a good result's seed etc.

Lock files hold character and ref data: keep them OUT of the skill folder / public repo.
No network, no credits.
"""
import argparse, datetime, hashlib, json, re, sys
from pathlib import Path

MANDATORY_NEG = ["animal ears", "kemonomimi", "tail"]
EMPHASIS_CAP = 1.3
NEG_CORE = ("animal ears, kemonomimi, tail, child, loli, photorealistic, 3d render, bad anatomy, bad hands, "
            "extra fingers, missing fingers, extra limbs, text, watermark, signature, speech bubble, lowres, blurry")
NO_TEXT = ("No speech bubbles, no text, no captions, no lettering, no sound-effect or onomatopoeia lettering, "
           "no comic panels, no watermark, no signature.")
TEMPLATE = "{STYLE_MEDIUM} {SCENE} {CHARACTERS} {LIGHT} {STYLE} {REF_LINE} {CLEAN} {NO_TEXT}"
FROZEN = ["canvas_style", "style_medium", "style_block", "light_block", "ref_line", "no_text_clause", "clean_line",
          "characters", "negative_core", "negative_extra", "engine", "params", "draft", "template"]


def sha(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def lock_hash(lock):
    frozen = {k: lock.get(k) for k in FROZEN}
    frozen["refs"] = [(r.get("role"), r.get("sha1")) for r in lock.get("refs", [])]  # media IDs excluded: they may be re-uploaded
    return sha(json.dumps(frozen, sort_keys=True, ensure_ascii=False))


def terms(s):
    return [t.strip() for t in re.split(r",", s or "") if t.strip()]


def problems(text, label):
    out = []
    if re.search(r"\bfox\b", text or "", re.I):
        out.append(f"{label}: forbidden token 'fox'")
    for m in re.finditer(r":\s*(\d+(?:\.\d+)?)\s*\)", text or ""):
        if float(m.group(1)) > EMPHASIS_CAP:
            out.append(f"{label}: emphasis {m.group(1)} > cap {EMPHASIS_CAP}")
    return out


def negative(lock, extra=""):
    seen, out = set(), []
    for t in terms(lock.get("negative_core") or NEG_CORE) + terms(lock.get("negative_extra", "")) + terms(extra):
        if t.lower() not in seen:
            seen.add(t.lower()); out.append(t)
    return ", ".join(out)


def validate(lock, extra_neg=""):
    p = []
    if lock.get("schema") != "mio.lock/1":
        p.append("schema must be mio.lock/1")
    neg = negative(lock, extra_neg)
    low = {t.lower() for t in terms(neg)}
    for m in MANDATORY_NEG:
        if m not in low:
            p.append(f"negative missing mandatory term '{m}'")
    for k in ("style_medium", "style_block", "light_block", "ref_line", "clean_line", "negative_core", "negative_extra"):
        p += problems(lock.get(k, ""), k)
    for c in lock.get("characters", []):
        for k in ("identity_colours", "face", "body"):
            p += problems(c.get(k, ""), f"{c.get('label')}.{k}")
        for n, w in (c.get("wardrobe") or {}).items():
            p += problems(w, f"{c.get('label')}.wardrobe.{n}")
    return p


def chars_text(lock, wardrobe):
    parts = []
    for c in lock.get("characters", []):
        label = c.get("label", "CHAR-A")
        wd = c.get("wardrobe") or {}
        pick = wardrobe.get(label) or next(iter(wd), None)
        bits = [c.get("identity_colours", ""), c.get("face", ""), c.get("body", ""), wd.get(pick, "") if pick else ""]
        bits = [b.strip() for b in bits if b.strip()]
        bits = [b if b[-1] in ".;!" else b + "." for b in bits]
        parts.append(f"{label}: " + " ".join(bits))
    return " ".join(parts)


def compose(lock, scene, draft=False, wardrobe=None, extra_neg="", seed=None):
    bad = validate(lock, extra_neg) + problems(scene, "scene") + problems(extra_neg, "neg-extra")
    if bad:
        raise SystemExit("REFUSED:\n  " + "\n  ".join(bad))
    tpl = lock.get("template") or TEMPLATE
    fill = {"STYLE_MEDIUM": lock.get("style_medium", ""), "SCENE": scene.strip(), "CHARACTERS": chars_text(lock, wardrobe or {}),
            "LIGHT": lock.get("light_block", ""), "STYLE": lock.get("style_block", ""), "REF_LINE": lock.get("ref_line", ""),
            "CLEAN": lock.get("clean_line", ""), "NO_TEXT": lock.get("no_text_clause") or NO_TEXT}
    prompt = tpl
    for k, v in fill.items():
        prompt = prompt.replace("{" + k + "}", v)
    prompt = re.sub(r"[ \t]+", " ", prompt).strip()
    params = dict(lock.get("params", {}))
    if draft:
        params.update(lock.get("draft", {}))
    elif params.get("batchSize", 1) != 1:
        params["batchSize"] = 1  # finals are one take per slot
    if seed is not None:
        params["seed"] = int(seed)
    neg = negative(lock, extra_neg)
    if len(terms(neg)) > 24:
        print(f"note: negative has {len(terms(neg))} terms; the core is ~18 (references/cost-pipeline.md §1)", file=sys.stderr)
    return {"prompt": prompt, "negativePrompt": neg, "params": params, "stage": "draft" if draft else "final",
            "prompt_sha256": sha(prompt), "negative_sha256": sha(neg), "lock_id": lock.get("id"),
            "lock_rev": lock.get("rev"), "lock_hash": lock_hash(lock)}


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save(path, lock):
    Path(path).write_text(json.dumps(lock, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def skeleton(lid, engine):
    return {"schema": "mio.lock/1", "id": lid, "rev": 1, "engine": engine, "canvas_style": "",
            "style_medium": "2D anime illustration of an original fictional adult, not a photograph.",
            "style_block": "", "light_block": "", "ref_line": "", "no_text_clause": NO_TEXT,
            "clean_line": "Correct hands, five fingers, no extra limbs.",
            "characters": [{"label": "CHAR-A", "identity_colours": "", "face": "", "body": "", "wardrobe": {"outfit-1": ""}}],
            "negative_core": NEG_CORE, "negative_extra": "",
            "params": {"modelVersionId": "2024383379556065549", "mode": "ultra", "width": 1728, "height": 2304,
                       "batchSize": 1, "promptHelper": "disable"},
            "draft": {"mode": "pro", "width": 1056, "height": 1408, "batchSize": 4},
            "template": TEMPLATE, "refs": [], "pins": [], "history": []}


def pin(lock, meta, index, note, verdict):
    out = meta.get("outputs", {})
    body = meta.get("body", {})
    ids = out.get("mediaIds", [])
    rec = {"pin": f"P{len(lock.get('pins', [])) + 1:02d}", "date": datetime.date.today().isoformat(),
           "engine": lock.get("engine"), "modelVersionId": body.get("modelVersionId"), "mode": body.get("mode"),
           "size": f"{body.get('width')}x{body.get('height')}", "batchSize": body.get("batchSize"), "index": index,
           "seed": out.get("seed", body.get("seed")),
           "seed_scope": "task (batch images do not get their own seed)" if (body.get("batchSize") or 1) > 1 else "task",
           "media_id": ids[index] if 0 <= index < len(ids) else None,
           "ref_media_ids": body.get("contextImages", []), "prompt_sha256": meta.get("prompt_sha256"),
           "negative_sha256": meta.get("negative_sha256"), "lock_hash": meta.get("lock_hash"), "lock_rev": meta.get("lock_rev"),
           "task": meta.get("task"), "credits": meta.get("paidQuota"), "note": note, "verdict": verdict}
    if rec["seed"] is None:
        print("WARNING: no seed in meta — engine did not return one; pin stores prompt hash/refs only.", file=sys.stderr)
    lock.setdefault("pins", []).append(rec)
    return rec


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("init"); a.add_argument("lock"); a.add_argument("--id", required=True); a.add_argument("--engine", default="TSUBAKI3")
    a = sub.add_parser("check"); a.add_argument("lock")
    a = sub.add_parser("compose"); a.add_argument("lock"); a.add_argument("--scene", required=True, help="file with the scene delta, or '-' for stdin")
    a.add_argument("--draft", action="store_true"); a.add_argument("--wardrobe", action="append", default=[], help="CHAR-A=outfit-1")
    a.add_argument("--neg-extra", default=""); a.add_argument("--seed", type=int)
    a = sub.add_parser("pin"); a.add_argument("lock"); a.add_argument("--meta", required=True); a.add_argument("--index", type=int, default=0)
    a.add_argument("--note", default=""); a.add_argument("--verdict", default="passed QC")
    n = ap.parse_args()
    if n.cmd == "init":
        if Path(n.lock).exists():
            sys.exit("exists, not overwriting: " + n.lock)
        save(n.lock, skeleton(n.id, n.engine)); print("wrote", n.lock); return
    lock = load(n.lock)
    if n.cmd == "check":
        bad = validate(lock)
        print("lock", lock.get("id"), "rev", lock.get("rev"), "hash", lock_hash(lock)[:6], "refs", len(lock.get("refs", [])), "pins", len(lock.get("pins", [])))
        print("OK" if not bad else "PROBLEMS:\n  " + "\n  ".join(bad)); sys.exit(1 if bad else 0)
    if n.cmd == "compose":
        scene = sys.stdin.read() if n.scene == "-" else Path(n.scene).read_text(encoding="utf-8")
        wd = dict(w.split("=", 1) for w in n.wardrobe)
        print(json.dumps(compose(lock, scene, n.draft, wd, n.neg_extra, n.seed), indent=2, ensure_ascii=False)); return
    if n.cmd == "pin":
        rec = pin(lock, load(n.meta), n.index, n.note, n.verdict); save(n.lock, lock)
        print(json.dumps(rec, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
