"""Every models module is listed here, so migrations see all the tables.

An import that fails must stop the app: a missing module would otherwise look
like a deleted table to Alembic.
"""


def load_models() -> None:
    import backend.app.auth.models  # noqa: F401
    import backend.app.ledger.models  # noqa: F401
    import backend.app.merchants.models  # noqa: F401
    import backend.app.moneycheck.models  # noqa: F401
    import backend.app.notifications.models  # noqa: F401
    import backend.app.payments.models  # noqa: F401
    import backend.app.payments.simulator  # noqa: F401
    import backend.app.payouts.models  # noqa: F401
    import backend.app.payouts.simulator  # noqa: F401
    import backend.app.staff.models  # noqa: F401
