from __future__ import annotations

import importlib.util
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "au_capital_markets_sim.py"
SPEC = importlib.util.spec_from_file_location("au_capital_markets_sim_root", SOURCE)
if SPEC is None or SPEC.loader is None:
    raise ImportError(f"Unable to load Capital Markets simulator from {SOURCE}")
MODULE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)

EXPORTED = getattr(MODULE, "__all__", None)
if EXPORTED is None:
    EXPORTED = [name for name in MODULE.__dict__.keys() if not name.startswith("__")]

globals().update({name: getattr(MODULE, name) for name in EXPORTED})
__all__ = list(EXPORTED)
