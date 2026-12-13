# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Shared fixtures; the synthetic scans themselves are in shapes.py."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import numpy.typing as npt
import pytest

# The tests import ``scanlab`` from the repository, not an installed copy.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.shapes import box_mesh  # noqa: E402


@pytest.fixture
def box() -> tuple[npt.NDArray[np.float64], npt.NDArray[np.int32]]:
    """A 40 x 20 x 10 box mesh (duplicate vertices along its edges)."""
    return box_mesh()

