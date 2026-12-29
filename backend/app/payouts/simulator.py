"""Stands in for the companies that pay out. No real money moves, nobody is looked up.

The last four digits can decide what happens. Every other number has a made-up
holder, always the same one.
"""

import zlib

SIMULATOR = "simulator"
NO_ACCOUNT = "0009"

NAMES = [
    "Abena Owusu",
    "Akosua Mensah",
    "Esi Appiah",
    "Kojo Asante",
    "Kwabena Boateng",
    "Kwame Osei",
    "Yaa Amoako",
    "Yaw Darko",
]


class SimulatedPayouts:
    async def holder(self, institution: str, number: str) -> str | None:
        if number.endswith(NO_ACCOUNT):
            return None
        return NAMES[zlib.crc32(f"{institution}{number}".encode()) % len(NAMES)]
