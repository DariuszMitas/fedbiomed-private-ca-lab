#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Send MnistTrainingPlan to nodes as Pending approval requests.

Does not approve — use GUI (18485/18486) or approve_training_plan.py.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lib import request_training_plan, tee_log_start


def main() -> int:
    tee_log_start("request-training-plan")
    request_training_plan()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
