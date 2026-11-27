"""Entry point at the repo root (RunPod Hub looks for handler.py in the root or .runpod/).

The worker code lives in src/ (see src/handler.py); this file only loads and starts it.
"""

import importlib.util
import os
import sys

_SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "src")
sys.path.insert(0, _SRC)
_spec = importlib.util.spec_from_file_location("fish_worker_handler", os.path.join(_SRC, "handler.py"))
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)

handler = _mod.handler
main = _mod.main

if __name__ == "__main__":
    main()
