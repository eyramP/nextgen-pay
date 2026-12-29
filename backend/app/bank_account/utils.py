import secrets
from decimal import ROUND_DOWN, ROUND_HALF_UP, ROUND_UP
from typing import Tuple
from decimal import Decimal

from fastapi import HTTPException, status
from backend.app.bank_account.enums import AccountCurrencyEnum
from backend.app.core.config import settings
from backend.app.core.logging import get_logger

logger = get_logger()

def get_currency_code(currency: AccountCurrencyEnum) -> str:
    currency_codes = {
        AccountCurrencyEnum.USD: settings.CURRENCY_CODE_USD,
        AccountCurrencyEnum.EUR: settings.CURRENCY_CODE_EUR,
        AccountCurrencyEnum.GBP: settings.CURRENCY_CODE_GBP,
        AccountCurrencyEnum.GHS: settings.CURRENCY_CODE_GHS,
    }

    currency_code = currency_codes.get(currency)
    if not currency_code:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"status": "error", "message": f"Invalid currency: {currency}"}
        )

    return currency_code

def split_into_digits(number: str | int) -> list[int]:
    return [int(digit) for digit in str(number)]

def calculate_luhn_check_digit(number: str) -> int:
    digits = split_into_digits(number)

    # It's odd positioned digits and even positioned digits
    odd_digits = digits[-1::-2]
    even_digits = digits[-2::-2]

    total = sum(odd_digits)

    for digit in even_digits:
        doubled = digit * 2
        total += sum(split_into_digits(doubled))

    return (10 - (total % 10)) % 10


def generate_account_number(currency: AccountCurrencyEnum) -> str:
    try:
        if not all([settings.BANK_CODE, settings.BANK_BRANCH_CODE]):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "status": "error",
                    "message": "Bank or Branch code not configured"
                }
            )

        currency_code = get_currency_code(currency)

        prefix = f"{settings.BANK_CODE}{settings.BANK_BRANCH_CODE}{currency_code}"
        remaining_digits = 16 - len(prefix) - 1
        random_digits = "".join(
            secrets.choice("0123456789") for _ in range(remaining_digits)
            )

        partial_account_number = f"{prefix}{random_digits}"

        check_digit = calculate_luhn_check_digit(partial_account_number)

        account_number = f"{partial_account_number}{check_digit}"

        return account_number
    except HTTPException as http_ex:
        logger.error(f"HTTP Exception in account number generation: {http_ex}")
        raise http_ex
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "status": "error",
                "message": f"Failed to generate account numner: {e}"
            }
        )

# This will come from an external API in real world applications
EXCHANGE_RATES = {
    "USD": {"EUR": Decimal("0.9"),"GBP": Decimal("0.79"),"GHS": Decimal("11.66"),},
    "EUR": {"USD": Decimal("1.08"),"GBP": Decimal("0.86"),"GHS": Decimal("12.66"),},
    "GBP": {"USD": Decimal("1.26"),"EUR": Decimal("1.17"),"GHS": Decimal("14.66"),},
    "GHS": {"USD": Decimal("0.086"),"EUR": Decimal("0.067"),"GBP": Decimal("0.055"),}
}

CONVERSION_FEE_RATE = Decimal("0.005")

def get_exchange_rate(
    from_currency: AccountCurrencyEnum,
    to_currency: AccountCurrencyEnum,
) -> Decimal:
    if from_currency == to_currency:
        return Decimal("1.0")

    try:
        rate = EXCHANGE_RATES[from_currency][to_currency]

        return rate.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    except KeyError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "status": "error",
                "message": f"Exchange rate not available for {from_currency} to {to_currency}"
            }
        )

def calculate_conversion(
    amount: Decimal,
    from_currency: AccountCurrencyEnum,
    to_currency: AccountCurrencyEnum,
) -> Tuple[Decimal, Decimal, Decimal]:
    """
    Function returns a tuple with
    1. Converted amount
    2. Exchange rate
    3. Conversion fee
    """
    if from_currency == to_currency:
        """
        This returns the original amount with no fee
        if from_currency == to_currency

        NB: quantize is used to round a decimal to a fix number of decimal places
        ROUND_HALF_UP: rounds the number that is a the third decimal up and add it 1 to the second decimal place one 
        """
        return amount, Decimal("1.0"), Decimal("0")
    exchange_rate = get_exchange_rate(from_currency, to_currency)

    """NB: quantize is used to round a decimal to a fix number of decimal places
        The fee rounds up and the payout rounds down, so converting
        back and forth can never create money
    """
    conversion_fee = (amount * CONVERSION_FEE_RATE).quantize(
        Decimal("0.01"), rounding=ROUND_UP
    )

    amount_after_fee = amount - conversion_fee

    converted_amount = (amount_after_fee * exchange_rate).quantize(
        Decimal("0.01"), rounding=ROUND_DOWN
    )

    if converted_amount <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "status": "error",
                "message": "Amount is too small to convert"
            }
        )

    return converted_amount, exchange_rate, conversion_fee