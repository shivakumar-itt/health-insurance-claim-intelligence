from __future__ import annotations

import pytest

from app.services.chat_wording import readable


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("The result is CANNOT_ASSESS.", "The result is cannot assess."),
        ("Treated on 2026-07-10.", "Treated on 10 July 2026."),
        ("38000.00 claimed, 0.00 deducted.", "₹38,000 claimed, ₹0 deducted."),
        ("INR 500000.00", "₹5,00,000"),
        ("₹12345678.00 in all", "₹1,23,45,678 in all"),
        ("It is 38000.00.", "It is ₹38,000."),
        ("100,000.00 rupees", "₹1,00,000"),
        # left alone
        ("A 20.00% share, 10.00 percent", "A 20.00% share, 10.00 percent"),
        ("Clause 3.10 and INR 40,000", "Clause 3.10 and INR 40,000"),
        ("Policy SYN-P1-1001, 01/04/2026", "Policy SYN-P1-1001, 01/04/2026"),
        ("On 2026-13-45", "On 2026-13-45"),
    ],
)
def test_readable(text: str, expected: str) -> None:
    assert readable(text) == expected
