# NextGen Pay

Payments for shops and sellers in Ghana: mobile money, cards, QR codes and USSD. Working name.

Everything here is for test mode. No real money moves until the company has its licence.

## Start it

1. Copy `.envs/.env.example` to `.envs/.env.local` and fill it in.
2. `make build`
3. Open http://localhost:3000. Emails arrive at http://localhost:8025.

`make test` runs the backend tests on a throwaway database. The last version of the old bank is the
git tag `bank-final`; it uses a separate database.

## Where things are

| Folder | What |
|---|---|
| `backend/app/auth` | People, sign-in and sessions |
| `backend/app/merchants` | Businesses, their teams and what each role may do |
| `backend/app/staff` | Access for our own staff |
| `backend/app/core` | Settings, database, email, limits and background tasks |
| `web` | The Next.js app |

## Putting it online

A web server must sit in front. It has to send `/api/v1` straight to the API and set
`X-Forwarded-For` itself, and `FORWARDED_ALLOW_IPS` must hold its address. Next.js trusts any address
a visitor claims, so without this the sign-in limits can be dodged.
