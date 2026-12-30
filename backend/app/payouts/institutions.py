"""Where a shop's money can go: a mobile money wallet or a bank account in Ghana"""

import re

from backend.app.core.phone import ghana_mobile, hidden_phone

WALLETS = {"mtn": "MTN MoMo", "telecel": "Telecel Cash", "at": "AT Money"}

BANKS = {
    "absa": "Absa Bank",
    "access": "Access Bank",
    "adb": "Agricultural Development Bank",
    "boa": "Bank of Africa",
    "cal": "CalBank",
    "cbg": "Consolidated Bank Ghana",
    "ecobank": "Ecobank",
    "fbn": "FBNBank",
    "fidelity": "Fidelity Bank",
    "first_atlantic": "First Atlantic Bank",
    "fnb": "First National Bank",
    "gcb": "GCB Bank",
    "gtbank": "Guaranty Trust Bank",
    "nib": "National Investment Bank",
    "omnibsic": "OmniBSIC Bank",
    "prudential": "Prudential Bank",
    "republic": "Republic Bank",
    "societe_generale": "Société Générale",
    "stanbic": "Stanbic Bank",
    "standard_chartered": "Standard Chartered Bank",
    "uba": "United Bank for Africa",
    "umb": "Universal Merchant Bank",
    "zenith": "Zenith Bank",
}

INSTITUTIONS = WALLETS | BANKS


def account_number(institution: str, typed: str) -> str:
    """The number without spaces. Raises ValueError with a text for people."""
    if institution in WALLETS:
        return ghana_mobile(typed)
    number = re.sub(r"[\s-]", "", typed)
    if not re.fullmatch(r"[0-9]{10,16}", number):
        raise ValueError("Enter the whole account number, 10 to 16 numbers")
    return number


def hidden_number(institution: str, number: str) -> str:
    return hidden_phone(number) if institution in WALLETS else f"••• {number[-4:]}"


def account_name(institution: str, number: str) -> str:
    """As people see it, like MTN MoMo 024 ••• 3456"""
    return f"{INSTITUTIONS[institution]} {hidden_number(institution, number)}"
