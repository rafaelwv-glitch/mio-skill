#!/usr/bin/env python3
"""Mio -> PixAI v2 runner for a lock file (stdlib + Pillow). Reads the key from env PIXAI_API_KEY, never prints it.

  mio_pixai.py task TASK_ID                        read-only: status, seed, credits, #images (no credits)
  mio_pixai.py submit LOCK.json --scene delta.txt --tag S1 [--draft] [--seed N] [--neg-extra ".."]
                      [--wardrobe CHAR-A=outfit-1] [--out DIR] [--dry-run]
      composes lock + scene delta, makes sure each ref has a LIVE PixAI media ID (re-uses the ID stored in the
      lock, re-uploads only if it expired), POSTs /v2/image/create, polls, downloads, writes TAG-meta.json
      (feed that to `mio_lock.py pin`). SUBMIT SPENDS CREDITS; --dry-run spends nothing and prints the body.
      Drafts use the lock's `draft` params (e.g. pro, batchSize 4); finals are forced to batchSize 1.

Status: the read path (`task`, media validation) and --dry-run were exercised; the create/poll/download path is
adapted from a runner that worked on 2026-11-28 but was not re-run end to end after this refactor.
"""
import argparse, hashlib, io, json, os, sys, time, urllib.error, urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import mio_lock as ML  # noqa: E402

API = "https://api.pixai.art/v2"


def key():
    k = os.environ.get("PIXAI_API_KEY", "").strip()
    if not k:
        sys.exit("PIXAI_API_KEY not set")
    return k


def call(method, url, body=None, raw=None, ctype="application/json", auth=True, timeout=90):
    h = {"Authorization": f"Bearer {key()}"} if auth else {}
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    if data is not None:
        h["Content-Type"] = ctype
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            b = r.read()
            return r.status, (json.loads(b) if b[:1] in (b"{", b"[") else b)
    except urllib.error.HTTPError as e:
        b = e.read()
        try:
            return e.code, json.loads(b)
        except Exception:
            return e.code, {"raw": b[:300].decode("utf-8", "replace")}


def media_ok(mid):
    st, r = call("GET", f"{API}/media/batch?ids={mid}&_={time.time()}")
    return st == 200 and isinstance(r, list) and bool(r) and (r[0].get("width") or 0) > 0


def upload(path):
    data = Path(path).read_bytes()
    ct = "image/png" if str(path).lower().endswith(".png") else "image/jpeg"
    for _ in range(3):
        st, r = call("POST", "https://api.pixai.art/v1/media/upload", raw=data, ctype=ct, timeout=120)
        mid = r.get("id") if st == 200 and isinstance(r, dict) else None
        if mid:
            for _ in range(40):
                if media_ok(mid):
                    return mid
                time.sleep(3)
    sys.exit(f"upload failed for {path}")


def ensure_refs(lock, lockpath, dry):
    ids = []
    changed = False
    for r in lock.get("refs", []):
        mid = r.get("pixai_media_id")
        if mid and (dry or media_ok(mid)):
            ids.append(mid); continue
        if dry:
            ids.append("<would-upload:" + str(r.get("path")) + ">"); continue
        p = Path(r["path"])
        if not p.exists():
            sys.exit(f"ref file missing and media ID expired: {p}")
        sha1 = hashlib.sha1(p.read_bytes()).hexdigest()
        if r.get("sha1") and r["sha1"] != sha1:
            sys.exit(f"ref changed on disk (sha1 differs from lock): {p}")
        r["sha1"] = sha1
        r["pixai_media_id"] = upload(p)
        r["uploaded"] = time.strftime("%Y-%m-%d")
        ids.append(r["pixai_media_id"]); changed = True
    if changed:
        ML.save(lockpath, lock)
    return ids


def cmd_task(tid):
    st, g = call("GET", f"{API}/task/{tid}")
    o = g.get("outputs") or {}
    print(json.dumps({"status": g.get("status"), "taskKind": g.get("taskKind"), "paidQuota": g.get("paidQuota"),
                      "seed": o.get("seed"), "images": len(o.get("mediaIds") or []), "http": st}, indent=1))


def cmd_submit(n):
    lock = ML.load(n.lock)
    wd = dict(w.split("=", 1) for w in n.wardrobe)
    comp = ML.compose(lock, Path(n.scene).read_text(encoding="utf-8"), n.draft, wd, n.neg_extra, n.seed)
    refs = ensure_refs(lock, n.lock, n.dry_run)
    body = dict(comp["params"])
    body["modelVersionId"] = str(body["modelVersionId"])
    body["prompt"], body["negativePrompt"] = comp["prompt"], comp["negativePrompt"]
    if refs:
        body["contextImages"] = refs[:3]
    if n.dry_run:
        print(json.dumps({k: v for k, v in body.items()}, indent=1, ensure_ascii=False))
        print(f"\n[dry-run] stage={comp['stage']} lock={comp['lock_id']}@{comp['lock_rev']}#{comp['lock_hash'][:6]} "
              f"prompt_sha256={comp['prompt_sha256'][:12]} — nothing sent, no credits spent")
        return
    st, p = call("POST", f"{API}/image/create", body)
    if not isinstance(p, dict) or "id" not in p:
        sys.exit(f"CREATE FAILED {st} {json.dumps(p)[:600]}")
    tid = p["id"]; print("task", tid, flush=True)
    t0, g = time.time(), {}
    while time.time() - t0 < 1500:
        time.sleep(8)
        _, g = call("GET", f"{API}/task/{tid}")
        print(g.get("status"), int(time.time() - t0), flush=True)
        if g.get("status") in ("completed", "failed", "cancelled"):
            break
    if g.get("status") != "completed":
        sys.exit("TASK END " + json.dumps({k: g.get(k) for k in ("status", "taskStatusMsgI18n")})[:600])
    o = g.get("outputs") or {}
    out = Path(n.out); out.mkdir(parents=True, exist_ok=True)
    from PIL import Image
    files = []
    for i, u in enumerate(o.get("mediaUrls") or []):
        if not u:
            continue
        with urllib.request.urlopen(u, timeout=120) as r:
            im = Image.open(io.BytesIO(r.read())).convert("RGB")
        f = out / (f"{n.tag}.png" if len(o["mediaUrls"]) == 1 else f"{n.tag}-{i + 1}.png")
        im.save(f); files.append(str(f)); print("saved", f, im.size)
    meta = {"task": tid, "paidQuota": g.get("paidQuota"), "stage": comp["stage"],
            "outputs": {"seed": o.get("seed"), "mediaIds": o.get("mediaIds")},
            "body": {k: v for k, v in body.items() if k not in ("prompt", "negativePrompt")},
            "prompt_sha256": comp["prompt_sha256"], "negative_sha256": comp["negative_sha256"],
            "lock_hash": comp["lock_hash"], "lock_rev": comp["lock_rev"], "files": files}
    (out / f"{n.tag}-meta.json").write_text(json.dumps(meta, indent=1))
    print("paid", g.get("paidQuota"), "seed", o.get("seed"), "(batch images share the task seed)" if len(files) > 1 else "")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("task"); a.add_argument("id")
    a = sub.add_parser("submit"); a.add_argument("lock"); a.add_argument("--scene", required=True); a.add_argument("--tag", required=True)
    a.add_argument("--draft", action="store_true"); a.add_argument("--seed", type=int); a.add_argument("--neg-extra", default="")
    a.add_argument("--wardrobe", action="append", default=[]); a.add_argument("--out", default="."); a.add_argument("--dry-run", action="store_true")
    n = ap.parse_args()
    cmd_task(n.id) if n.cmd == "task" else cmd_submit(n)


if __name__ == "__main__":
    main()
