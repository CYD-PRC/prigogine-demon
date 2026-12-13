#!/usr/bin/env python3
"""Slice 16/17 demo + repeatable check script: audit-chain path end to end (box only, synthetic data).

1. build a small synthetic A-format segmented audit chain (with the 381660-style
   legacy termination shape) and verify it with the streaming verifier;
2. body loop ticks through AuditedGearDecider (server gear = chain-derived gear
   cross-checked with top-level current_gear) and records WORK_DONE / POLL_OK
   in the segmented audit chain;
3. simulate one tick whose WORK_DONE append fails -> result_unrecorded;
4. read-only tick reconciliation, then resumable cursor (first run + resume).
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AC = ROOT / "audit_chain"
for p in (str(ROOT), str(AC)):
    if p not in sys.path:
        sys.path.insert(0, p)

from prigogine.body_loop import BodyLoop, FileUpstream  # noqa: E402
from prigogine.derived_state import DerivedState  # noqa: E402
from prigogine.event_stream import EventStream  # noqa: E402
from streaming_chain import ChainVerifier, iter_base_events, iter_segment_events, segment_paths  # noqa: E402
from incremental_append import IncrementalAppender  # noqa: E402
from audited_decision import AuditedGearDecider  # noqa: E402
from tick_reconcile import reconcile_ticks  # noqa: E402
from reconcile_cursor import ResumableReconciler  # noqa: E402


def chain_digest(d: Path) -> str:
    h = hashlib.sha256()
    for p in [d / "events.json"] + segment_paths(d / "audit-segments"):
        h.update(p.name.encode())
        h.update(p.read_bytes())
    return h.hexdigest()


def tail_types(d: Path, n: int) -> list[str]:
    evs = [e for e, _, _ in iter_base_events(d / "events.json")]
    for p in segment_paths(d / "audit-segments"):
        evs += [e for e, _, _ in iter_segment_events(p)]
    return [f'{e.get("event_id")}:{e.get("event_type")}' for e in evs[-n:]]


def show(label: str, r: dict) -> None:
    keys = ("status", "reason", "fenced", "server_gear", "server_gear_display", "server_gear_origin",
            "audit_event_id", "work_event_id", "poll_event_id", "work_recorded", "poll_recorded")
    print(f"{label}: " + json.dumps({k: r.get(k) for k in keys if k in r}, ensure_ascii=False))


def check(cond: bool, msg: str = "") -> None:
    """Explicit check: unlike `assert`, it is not removed by python -O."""
    if not cond:
        raise SystemExit(f"CHECK FAILED {msg}".rstrip())


def main() -> None:
    data = ROOT / "examples" / "_demo_data"
    if data.exists():
        shutil.rmtree(data)
    chain = data / "chain"
    subprocess.run([sys.executable, str(AC / "gen_chain.py"), "--out", str(chain),
                    "--base-events", "40", "--segment-events", "20", "--segments", "2",
                    "--legacy-at", "30"], check=True, capture_output=True)
    v = ChainVerifier(chain / "events.json", chain / "audit-segments", chain / "ck.json").verify()
    gear = v.derived_gear
    (chain / "audit-segments" / "state.json").write_text(json.dumps({
        "current_gear": gear, "control_entropy": 0.0, "last_activity_time": 0.0,
        "autogpt_sc": 0, "autogpt_event_count": 0, "autogpt_tool_calls": 0, "gear_source": "api"}))
    print(f"[1] chain verified ok={v.ok} total={v.total_verified} legacy_exemptions={v.legacy_exemptions} "
          f"chain_derived_gear={gear}")
    check(v.ok and v.total_verified == 60 and v.legacy_exemptions == [30] and gear == 2)

    appender = IncrementalAppender(chain / "events.json", chain / "audit-segments", chain / "ck.json")
    body = data / "body"
    stream = EventStream(body / "stream")
    state = DerivedState(body / "checkpoint.json")
    spool = body / "spool.jsonl"
    loop = BodyLoop(stream, state, FileUpstream(spool), body_id="demo-body",
                    audit_decider=AuditedGearDecider(appender), audit_results=True)

    print("[2] upstream absent")
    r2 = loop.tick()
    show("  tick", r2)
    check(r2["status"] == "continue" and r2["reason"] == "upstream_absent" and r2["fenced"] is False)
    check(r2["server_gear"] == 2 and r2["server_gear_display"] == 2)
    check(r2["server_gear_origin"].startswith("cross_checked:"))

    spool.parent.mkdir(parents=True, exist_ok=True)
    spool.write_text(json.dumps({"id": "demo-1", "action": "explore", "claimed_gear": 4}) + "\n")
    print("[3] authorized tick (explore, claimed_gear=4)")
    r3 = loop.tick()
    show("  tick", r3)
    check(r3["status"] == "ok" and r3["server_gear"] == 2)
    check((r3["audit_event_id"], r3["work_event_id"], r3["poll_event_id"]) == (61, 62, 63))
    check(r3["work_recorded"] and r3["poll_recorded"])

    spool.write_text(json.dumps({"id": "demo-2", "action": "shell", "claimed_gear": 4}) + "\n")
    print("[4] denied tick (shell needs gear 4, claimed_gear=4 ignored)")
    r4 = loop.tick()
    show("  tick", r4)
    check(r4["status"] == "denied" and r4["reason"] == "server_gear_below_required")
    check(r4["decision"]["claimed_gear"] == 4 and r4["server_gear"] == 2)

    spool.write_text(json.dumps({"id": "demo-3", "action": "explore"}) + "\n")
    orig = appender.append

    def fail_work(event, **kw):
        if event is not None and event.get("event_type") == "WORK_DONE":
            raise OSError("simulated WORK_DONE append failure")
        return orig(event, **kw)
    appender.append = fail_work
    print("[5] authorized tick, WORK_DONE append fails")
    r5 = loop.tick()
    show("  tick", r5)
    appender.append = orig
    check(r5["status"] == "result_unrecorded" and r5["reason"] == "authorized_result_not_recorded")
    check(r5["audit_event_id"] == 65 and not r5["work_recorded"] and not r5["poll_recorded"])

    tail = tail_types(chain, 7)
    print("[6] audit chain tail:", tail)
    check(tail[-5:] == ["61:AUTH_DECISION", "62:WORK_DONE", "63:POLL_OK",
                         "64:AUTH_DECISION", "65:AUTH_DECISION"])

    before = chain_digest(chain)
    out = reconcile_ticks(chain / "events.json", chain / "audit-segments", chain / "ck.json")
    print(f"[7] read-only reconcile: trusted={out.trusted} scanned={out.events_scanned} "
          f"incomplete_work={[(r['auth_event_id'], r['action']) for r in out.incomplete_work]} "
          f"work_without_poll={len(out.work_without_poll)}")
    check(out.trusted and out.events_scanned == 65)
    check([(r["auth_event_id"], r["action"]) for r in out.incomplete_work] == [(65, "explore")])
    check(out.work_without_poll == [])

    rc = ResumableReconciler(chain / "events.json", chain / "audit-segments", chain / "ck.json",
                             data / "reconcile.json")
    o1 = rc.run()
    o2 = rc.run()
    print(f"[8] cursor first run: trusted={o1.trusted} scanned={o1.events_scanned} "
          f"incomplete={len(o1.incomplete_work)}")
    print(f"    cursor resume:    trusted={o2.trusted} from_cursor={getattr(o2, 'started_from_reconcile_checkpoint', None)} "
          f"scanned={o2.events_scanned} incomplete={len(o2.incomplete_work)}")
    check(o1.trusted and o1.events_scanned == 65 and len(o1.incomplete_work) == 1)
    check(o2.trusted and getattr(o2, "started_from_reconcile_checkpoint", False))
    check(o2.events_scanned == 0 and len(o2.incomplete_work) == 1)
    unchanged = chain_digest(chain) == before
    print(f"[9] audit chain unchanged by reconciliation: {unchanged}")
    check(unchanged)

    # [10] unreadable top-level gear -> display unknown, not slice-1 default 1
    st = chain / "audit-segments" / "state.json"
    saved = st.read_text()
    st.write_text("{broken")
    r10 = loop.tick()
    st.write_text(saved)
    print("[10] upstream absent, segment state.json unreadable")
    show("  tick", r10)
    check(r10["status"] == "continue" and r10["fenced"] is False)
    check(r10["server_gear"] is None and r10["server_gear_display"] == "unknown")

    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
