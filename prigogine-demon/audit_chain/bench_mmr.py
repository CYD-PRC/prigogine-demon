"""Slice 12 benchmark: MMR vs flat block hashes on the big synthetic chain copy."""
import json, os, shutil, sys, time, tracemalloc
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import merkle_prefix as mp
from streaming_chain import ChainVerifier
from incremental_append import IncrementalAppender

d = HERE / "tests_append" / "_t" / "s12_big"
(d / "audit-segments" / "state.json").write_text(json.dumps({"current_gear": 3, "control_entropy": 0.0, "last_activity_time": 0.0, "autogpt_sc": 0, "autogpt_event_count": 0, "autogpt_tool_calls": 0, "gear_source": "api"}))
ck = d / "ck.json"

t = time.perf_counter(); v = ChainVerifier(d / "events.json", d / "audit-segments", ck, with_mmr=True).verify(); t_cold = time.perf_counter() - t
c = json.loads(ck.read_text())
print("cold verify with mmr: ok", v.ok, "total", v.total_verified, "legacy", v.legacy_exemptions, "s", round(t_cold, 2))
prefix_total = sum(int(m["offset"]) for m in c["files"].values())
peaks = sum(len(m["mmr"]["peaks"]) for m in c["files"].values())
blocks = sum(len(m.get("block_hashes", [])) for m in c["files"].values())
mmr_bytes = sum(len(json.dumps(m["mmr"])) for m in c["files"].values())
blk_bytes = sum(len(json.dumps(m.get("block_hashes", []))) for m in c["files"].values())
print("verified prefix bytes", prefix_total, "| mmr peaks total", peaks, "mmr json bytes", mmr_bytes,
      "| flat block hashes", blocks, "bytes", blk_bytes, "| checkpoint file", ck.stat().st_size)

def rewrite(path, pos):
    with open(path, "r+b") as fh:
        fh.seek(pos); b = fh.read(1); fh.seek(pos); fh.write(bytes([b[0] ^ 0x01]))
    return b

clean = d / "ck.clean.json"
shutil.copy(ck, clean)
seg = d / "audit-segments" / "segment-000012.jsonl"
for mode in ("none", "blocks", "mmr"):
    shutil.copy(clean, ck)
    orig = rewrite(seg, seg.stat().st_size // 2)
    a = IncrementalAppender(d / "events.json", d / "audit-segments", ck, prefix_check=mode)
    tracemalloc.start()
    t = time.perf_counter()
    try:
        r = a.append({"event_type": "TOOL_CALL", "actor": "bench"}, memory_gear_source="api"); res = f"APPENDED id={r.event['event_id']}"
    except Exception as e:
        res = f"REFUSED {type(e).__name__}: {str(e)[:60]}"
    dt = time.perf_counter() - t
    _, peak = tracemalloc.get_traced_memory(); tracemalloc.stop()
    with open(seg, "r+b") as fh:  # restore
        fh.seek(seg.stat().st_size // 2); fh.write(orig)
    print(f"middle rewrite, prefix_check={mode}: {res} | prefix bytes read {a.prefix_bytes_read} | {dt*1000:.1f} ms | peak {peak/1024:.0f} KiB")

# clean append growth cost
for mode in ("none", "mmr"):
    shutil.copy(clean, ck)
    a = IncrementalAppender(d / "events.json", d / "audit-segments", ck, prefix_check=mode)
    ts = []
    tracemalloc.start()
    for i in range(10):
        t = time.perf_counter(); a.append({"event_type": "TOOL_CALL", "actor": "bench"}, memory_gear_source="api"); ts.append(time.perf_counter() - t)
    _, peak = tracemalloc.get_traced_memory(); tracemalloc.stop()
    c2 = json.loads(ck.read_text())
    print(f"clean append prefix_check={mode}: avg {sum(ts)/len(ts)*1000:.2f} ms | per-append prefix check bytes {a.prefix_bytes_read} | ckpt {ck.stat().st_size} B | peak {peak/1024:.0f} KiB")

# mmr extend cost alone
target = sorted((d / "audit-segments").glob("segment-*.jsonl"))[-1]
c = json.loads(clean.read_text())
m = c["files"][target.name]["mmr"]
ctr = mp._Counter(); t = time.perf_counter(); mp.extend_mmr(target, m, target.stat().st_size, ctr); dt = time.perf_counter() - t
print(f"mmr extend (no new bytes): read {ctr.bytes_read} B, {dt*1000:.2f} ms")
