import json, resource, subprocess, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

def child(scheme, ck, root):
    from streaming_chain import ChainVerifier
    t = time.perf_counter()
    r = ChainVerifier(root/"events.json", root/"audit-segments", ck, fingerprint=scheme).verify()
    return {"scheme": scheme, "seconds": round(time.perf_counter()-t, 3),
            "peak_rss_mib": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024, 1),
            "from_checkpoint": r.started_from_checkpoint, "this_run": r.events_verified_this_run, "ok": r.ok}

if sys.argv[1] == "--child":
    print(json.dumps(child(sys.argv[2], sys.argv[3], Path(sys.argv[4])))); sys.exit()

from streaming_chain import _canonical_event_hash
root = Path(sys.argv[1])
cks = {}
for scheme in ("edges", "blocks"):
    ck = str(root/f"resume-{scheme}.json"); cks[scheme] = ck
    subprocess.run([sys.executable, __file__, "--child", scheme, ck, str(root)], capture_output=True, check=True)
seg = sorted((root/"audit-segments").glob("segment-*.jsonl"))[-1]
prev = json.loads(seg.read_bytes().splitlines()[-1])
with open(seg, "ab") as fh:
    for k in range(100):
        e = {"event_id": prev["event_id"]+1, "timestamp": 1.0, "event_type": "TOOL_CALL", "actor": "runtime",
             "prev_hash": prev["hash"], "details": {"n": k}}
        e["hash"] = _canonical_event_hash(e); prev = e
        fh.write((json.dumps(e, ensure_ascii=False, sort_keys=True)+"\n").encode())
for scheme in ("edges", "blocks"):
    out = subprocess.run([sys.executable, __file__, "--child", scheme, cks[scheme], str(root)], capture_output=True, text=True, check=True)
    print("resume_with_100_new", out.stdout.strip())
