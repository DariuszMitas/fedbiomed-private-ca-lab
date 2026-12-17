#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Mint one-time step-ca tokens (password from secrets/password)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lib import LAB_DIR, mint_tokens


def main() -> int:
    mint_tokens()
    print(f"Tokens in {LAB_DIR}/oob/outbox/ and component pki/inbox/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
