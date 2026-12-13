#!/usr/bin/env python3
"""SMMB Mind State Contract v1: canonical authority and committed apply."""
import hashlib
import json
import math

SCHEMA = "smmb.mind_state.v1"
VOTERS = {"server-a-01", "server-b-01", "server-c-01"}
QUORUM_SIZE = 2


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def authority_digest(value):
    sc = value.get("sc") or {}
    tuple_value = {
        "mind_epoch": value.get("mind_epoch"),
        "leader": value.get("leader"),
        "term": value.get("term"),
        "commit_index": value.get("commit_index"),
        "dynamic_sc": sc.get("dynamic_sc"),
        "gear": sc.get("gear"),
        "policy_mode": sc.get("policy_mode"),
    }
    return hashlib.sha256(_canonical(tuple_value)).hexdigest()


def expected_policy(dynamic_sc):
    if dynamic_sc is None:
        return "manual"
    if dynamic_sc >= 2.75:
        return "freeze"
    if dynamic_sc >= 2.0:
        return "restricted"
    return "normal"


def _integer(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def authority_version(value):
    proof = value.get("commit_proof") or {}
    return (int(value.get("mind_epoch") or 0), int(value.get("term") or 0),
            int(value.get("commit_index") or 0), int(proof.get("entry_index") or 0))


_version = authority_version


def _result(changed, reason, authority):
    return {"changed": changed, "reason": reason, "authority": authority}


def _validate_sc(value):
    if value.get("schema") != SCHEMA:
        return "mind_state_schema_invalid"
    if not _integer(value.get("mind_epoch")) or not _integer(value.get("term")):
        return "mind_state_version_invalid"
    if not isinstance(value.get("leader"), str) or not value.get("leader"):
        return "mind_state_leader_invalid"
    sc = value.get("sc") or {}
    dynamic = sc.get("dynamic_sc")
    if dynamic is not None and (isinstance(dynamic, bool) or
                                not isinstance(dynamic, (int, float)) or
                                not math.isfinite(dynamic)):
        return "dynamic_sc_invalid"
    if not _integer(sc.get("gear")):
        return "gear_invalid"
    if sc.get("policy_mode") != expected_policy(dynamic):
        return "policy_mode_mismatch"
    return None


def _validate_proof(entry, commit_index, proof):
    if not _integer(commit_index):
        return "commit_index_invalid"
    if not isinstance(entry, dict) or not isinstance(proof, dict):
        return "commit_proof_missing"
    index = entry.get("index")
    if not _integer(index) or proof.get("entry_index") != index:
        return "commit_proof_index_mismatch"
    if index > commit_index:
        return "uncommitted_mind_state"
    if not proof.get("entry_hash") or proof.get("entry_hash") != entry.get("hash"):
        return "commit_proof_hash_mismatch"
    quorum = proof.get("quorum")
    if not isinstance(quorum, list) or len(set(quorum)) < QUORUM_SIZE:
        return "commit_proof_quorum_invalid"
    if len(quorum) != len(set(quorum)) or not set(quorum).issubset(VOTERS):
        return "commit_proof_voters_invalid"
    return None


def validate_authority(value):
    """Validate an already applied authority, including its stored proof."""
    error = _validate_sc(value)
    if error:
        return error
    if not _integer(value.get("commit_index")):
        return "commit_index_invalid"
    entry = {"index": (value.get("commit_proof") or {}).get("entry_index"),
             "hash": (value.get("commit_proof") or {}).get("entry_hash")}
    error = _validate_proof(entry, value["commit_index"], value.get("commit_proof"))
    if error:
        return error
    if value.get("authority_digest") != authority_digest(value):
        return "authority_digest_mismatch"
    return None


def is_committed(value):
    return isinstance(value, dict) and validate_authority(value) is None


def apply_committed(current, candidate, entry, commit_index, proof):
    """Return a new committed authority or leave current unchanged."""
    current = current if isinstance(current, dict) else {}
    if not isinstance(candidate, dict):
        return _result(False, "mind_state_invalid", current)
    error = _validate_sc(candidate)
    if error:
        return _result(False, error, current)
    error = _validate_proof(entry, commit_index, proof)
    if error:
        return _result(False, error, current)
    logged = (entry.get("payload") or {}).get("mind_state")
    if not isinstance(logged, dict) or _canonical(logged) != _canonical(candidate):
        return _result(False, "mind_state_payload_mismatch", current)
    if not _integer(candidate.get("commit_index")) or candidate["commit_index"] > commit_index:
        return _result(False, "commit_index_invalid", current)
    if candidate.get("leader") != entry.get("leader"):
        return _result(False, "mind_state_leader_mismatch", current)
    if candidate.get("term") != entry.get("term"):
        return _result(False, "mind_state_term_mismatch", current)
    if candidate.get("authority_digest") is not None and \
            candidate.get("authority_digest") != authority_digest(candidate):
        return _result(False, "authority_digest_mismatch", current)

    authority = json.loads(json.dumps(candidate, ensure_ascii=False, allow_nan=False))
    authority["commit_index"] = commit_index
    authority["commit_proof"] = {
        "entry_index": proof["entry_index"],
        "entry_hash": proof["entry_hash"],
        "quorum": sorted(set(proof["quorum"])),
    }
    authority["authority_digest"] = authority_digest(authority)
    error = validate_authority(authority)
    if error:
        return _result(False, error, current)
    if not current:
        return _result(True, "applied", authority)
    if current.get("authority_digest") == authority["authority_digest"] and is_committed(current):
        return _result(False, "idempotent", current)
    current_version = _version(current)
    new_version = _version(authority)
    if new_version < current_version:
        return _result(False, "stale_mind_state", current)
    if new_version == current_version:
        return _result(False, "mind_state_conflict", current)
    return _result(True, "applied", authority)
