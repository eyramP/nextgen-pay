# Rules for working on NextGen Pay

- **Modules**: each folder in `backend/app` owns its tables and routes. Other modules call its
  `service.py`, never its tables' internals.
- **Merchant routes** live under `/merchants/{merchant_id}` and always use `require_permission`.
  A merchant that isn't yours gets the same 404 as one that doesn't exist.
- **Staff routes** always use `require_staff` with every allowed role named. What staff do is saved
  with `staff/activity.record`, in the same commit.
- **Money** is whole pesewas or `Decimal`, never `float`. Lock the row, and save the idempotency key
  in the same commit as the money.
- **Ledger**: money moves only through `ledger/service.record`, in the same commit as the change that
  caused it. Entries add up to zero and are never edited; correct a mistake with a new transaction.
- **Providers**: a timeout or lost reply is never a failure. Save the payment before calling the
  provider, and settle it only through `payments/service.apply_result`.
- **Errors** use `api_error`; their text is shown to people as it is.
- **New tables**: add the module to `core/model_registry.py`, then `make migrations name="..."`.
- **Emails, codes and documents** never go into logs, task results or URLs.
- **Card numbers** never reach our servers.
- **Simulated payments** are always labelled as simulated.
- **Web**: read the guides in `web/node_modules/next/dist/docs` first; this Next.js differs from
  older ones. Screens work on a phone, with tap targets of at least 40px.
- **Look**: "Susu card", in teal `#096c6c` and white, set in `web/src/app/globals.css`. Use the
  colour names and `teal-50` to `teal-900` there, never new hex values. Text on white needs
  `teal-500` or darker. Days are boxes only in the small sales calendar on the dashboard, never as
  decoration. Light and dark mode follow the device.
- **Done** means `make test` and `make lint` pass, and the screens were tried in a browser.

## This project's own checks

Run these after the code reviews, before asking to commit:

- **Money**: `make ledger` balances after trying the change, and new money code has tests for repeated
  requests and many at once.
- **Migrations**: upgrade works on a database that already has data, and downgrade works.
- **Access**: another merchant's data gives a 404, and every role was tested.
- **Simulated** payments are labelled on every screen that shows them.
- **Screens** work on a phone and by keyboard, in light and dark mode, with loading, empty and error
  states.

Money, sign-in and personal data changes get every review, however small. Specs and tickets live in
`.scratch/<feature>/` and are committed with the work.
