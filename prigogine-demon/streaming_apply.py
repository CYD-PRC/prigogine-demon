"""Compatibility export for packaged ``streaming_apply``.

Loads the canonical implementation from ``followers/streaming_apply.py`` so the
existing top-level import used by follower_streaming works after installation.
"""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys

_IMPL_PATH = Path(__file__).resolve().parent / "followers" / "streaming_apply.py"
_SPEC = spec_from_file_location("_streaming_apply_impl", _IMPL_PATH)
if _SPEC is None or _SPEC.loader is None:
    raise ImportError(f"cannot load streaming_apply from {_IMPL_PATH}")
_IMPL = module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _IMPL
_SPEC.loader.exec_module(_IMPL)

for _name, _value in vars(_IMPL).items():
    if not _name.startswith("_"):
        globals()[_name] = _value
