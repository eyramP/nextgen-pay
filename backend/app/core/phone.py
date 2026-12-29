import re
from typing import Annotated

from pydantic import AfterValidator


def ghana_mobile(value: str) -> str:
    """024 412 3456 and +233 24 412 3456 both become 233244123456.

    The network is not checked, because people keep their number when they switch.
    """
    match = re.fullmatch(r"(?:\+?233|0)([25][0-9]{8})", re.sub(r"[\s-]", "", value))
    if not match:
        raise ValueError("Enter a Ghana mobile number, like 024 412 3456")
    return "233" + match.group(1)


def hidden_phone(phone: str) -> str:
    """233244123456 becomes 024 ••• 3456"""
    return f"0{phone[3:5]} ••• {phone[-4:]}"


# Nobody outside gets a customer's whole number, not even the shop
HiddenPhone = Annotated[str, AfterValidator(hidden_phone)]
