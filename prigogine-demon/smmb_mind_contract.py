"""Compatibility export for the packaged ``smmb_mind_contract`` module.

The canonical implementation remains in ``followers/source-b/``. This thin loader
only makes the existing top-level import used by followers work after installation;
it does not duplicate or modify the implementation.
"""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys

_IMPL_PATH = Path(__file__).resolve().parent / "followers" / "source-b" / "smmb_mind_contract.py"
_SPEC = spec_from_file_location("_smmb_mind_contract_impl", _IMPL_PATH)
if _SPEC is None or _SPEC.loader is None:
    raise ImportError(f"cannot load smmb_mind_contract from {_IMPL_PATH}")
_IMPL = module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _IMPL
_SPEC.loader.exec_module(_IMPL)

for _name, _value in vars(_IMPL).items():
    if not _name.startswith("_"):
        globals()[_name] = _value
