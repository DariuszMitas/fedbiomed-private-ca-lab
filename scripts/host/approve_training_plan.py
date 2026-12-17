#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Approve Pending training plans on hospital-a and hospital-b (non-interactive).

Alternative to clicking Approve in the node GUI after request_training_plan.py.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lib import approve_training_plans, tee_log_start


def main() -> int:
    tee_log_start("approve-training-plan")
    approve_training_plans()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
