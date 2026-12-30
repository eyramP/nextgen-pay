# Running NextGen Pay

## Trying it on a phone

1. Connect the phone and this computer to the same Wi-Fi.
2. `make phone`. It shows the address to open on the phone.
3. On this computer, open **Get paid** and scan the code with the phone.

Only the web app is opened, and it passes on what the app asks the API under `/api/v1`. The API's own
port, the database, inbox and other tools stay closed. Anyone on the Wi-Fi can open the app, so use
one you trust. `make down` closes it again, and so does
`make build`.

Emails still arrive at http://localhost:8025 on this computer, and their links only work here. To
sign in on the phone, type the code from the email there.

If the phone can't open it:

- Allow incoming connections for Docker in the computer's firewall settings.
- Guest Wi-Fi often keeps devices apart. Use another network or the phone's hotspot.
- The address changes with the Wi-Fi. Run `make phone` again, or give it the right one:
  `make phone ip=192.168.1.20`

## The daily money check

Each day from 6:00 am, Ghana time, we ask the providers how much money they hold and compare it with
our ledger. Payments, refunds and payouts still under way are left out. A difference is logged as an
error every day until it is solved, and is under **To do** for finance and admins. `make ledger` shows it
at any time. Nothing is corrected by itself and payouts go on, so a person has to find out what happened.

## Putting it online

Set `SITE_URL` for the web app to the public address, such as `https://pay.example.com`. The QR codes
use it, whatever address the owner opened.

A web server must sit in front. It has to send `/api/v1` straight to the API and set
`X-Forwarded-For` itself, and `FORWARDED_ALLOW_IPS` must hold its address. Next.js trusts any address
a visitor claims, so without this the sign-in and payment limits can be dodged.
