from typing import Annotated

from fastapi import Header

# The same value again returns what the first request made, so a retry never does it twice
IdempotencyKey = Annotated[
    str, Header(min_length=8, max_length=100, pattern=r"^[\x21-\x7e]+$")
]
