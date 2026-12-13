import cProfile, pstats, sys, json, io
from pathlib import Path
sys.argv = [sys.argv[0]]
import compare_real_apply as c
import synth_real
dd = Path("_prof"); 
entries, proofs = synth_real.build(3000, pad=True)
dd.mkdir(exist_ok=True)
log = dd/"log.jsonl"; synth_real.write_log(log, entries)
w = dd/"legacy"; c.prepare(w, log, proofs, 3000)
mod = c.load_module("legacy_follower", c.FOLLOWERS/"source-b"/"follower.py")
c.bind(mod, w)
st = mod._load_state()
pr = cProfile.Profile(); pr.enable()
mod._apply_local_committed(st)
pr.disable()
s = io.StringIO(); pstats.Stats(pr, stream=s).sort_stats("cumulative").print_stats(14)
print(s.getvalue())
