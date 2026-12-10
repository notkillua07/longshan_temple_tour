"""The answer ends with exactly one canonical source line, whatever the model wrote (brief 1.7)."""

import pytest

from agent.engines.base import finalize
from agent.knowledge import get_kb


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("Founded in 1738 [B].\nSources: [B], [W1], [ZZ]", "Founded in 1738 [B].\n\nSources: [B], [W1]"),
        ("Open 06:00-21:30 per [T2]. Sources: [B], [T2]", "Open 06:00-21:30 per [T2].\n\nSources: [B], [T2]"),
        # real output of the local model on Q8: two source lists in a row
        ("Check the details. Sources: [B], [T2], [V2]; Sources: [B], [W1].", "Check the details.\n\nSources: [B], [W1], [T2], [V2]"),
        ("I don't know who painted it.\nSources: [B]", "I don't know who painted it."),
    ],
)
def test_one_source_line(raw, expected):
    assert finalize(raw, get_kb(), allowed=None)[0] == expected
