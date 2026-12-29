"""Money is always whole pesewas. 100 pesewas are 1 cedi."""

BASIS_POINTS = 10_000


def cedis(pesewas: int) -> str:
    sign = "-" if pesewas < 0 else ""
    whole, part = divmod(abs(pesewas), 100)
    return f"{sign}GHS {whole:,}.{part:02}"


def percentage_fee(amount: int, fee_bps: int) -> int:
    """195 basis points is 1.95%. Rounded to the nearest pesewa, halves up."""
    return (amount * fee_bps + BASIS_POINTS // 2) // BASIS_POINTS
