# Rules for working on NextGen Pay

- **Modules**: each folder in `backend/app` owns its tables and routes. Other modules call its
  `service.py`, never its tables' internals.
- **Merchant routes** live under `/merchants/{merchant_id}` and always use `require_permission`.
  A merchant that isn't yours gets the same 404 as one that doesn't exist.
- **Staff routes** always use `require_staff` with every allowed role named.
- **Money** is whole pesewas or `Decimal`, never `float`. Lock the row, and save the idempotency key
  in the same commit as the money.
- **Errors** use `api_error`; their text is shown to people as it is.
- **New tables**: add the module to `core/model_registry.py`, then `make migrations name="..."`.
- **Emails, codes and documents** never go into logs, task results or URLs.
- **Card numbers** never reach our servers.
- **Simulated payments** are always labelled as simulated.
- **Web**: read the guides in `web/node_modules/next/dist/docs` first; this Next.js differs from
  older ones. Screens work on a phone, with tap targets of at least 40px.
- **Done** means `make test` and `make lint` pass, and the screens were tried in a browser.
