# NextGen Pay

**Payments for shops and sellers in Ghana.** Customers scan a code and pay with mobile money or a card.
The shop sees the money arrive live, and gets it in its own account the next working morning.

[![CI](https://github.com/eyramP/nextgen-pay/actions/workflows/ci.yml/badge.svg?branch=nextgen-pay)](https://github.com/eyramP/nextgen-pay/actions/workflows/ci.yml)

> [!IMPORTANT]
> NextGen Pay is in development and runs in test mode only. Mobile money, cards, payouts and refunds are
> simulated, and **no real money moves**. It goes live only once the company has its licence.

![The shop's Home page, with sales for the last 30 days and the latest payments](docs/images/home.png)

| Paying a shop | The receipt |
|:---:|:---:|
| <img src="docs/images/checkout.png" width="280" alt="Checkout with an amount and a choice of MTN MoMo, Telecel Cash, AT Money or card"> | <img src="docs/images/receipt.png" width="280" alt="Receipt for a paid payment, with the shop, amount, date and reference"> |

## What it does

**For customers**

- Pay by scanning a shop's QR code or opening its link, without an app or an account
- Choose MTN MoMo, Telecel Cash, AT Money, Visa or Mastercard
- Keep a receipt, and hear on their device when the payment is paid, fails or is refunded

**For shops**

- See payments arrive live, with totals by period and a sales calendar
- Share one permanent code, or ask for an exact amount with a code that works once
- Get paid automatically at 7:00 am, Ghana time, on working days
- Refund all or part of a payment
- Get notifications about payments, payouts and refunds

**For keeping money safe**

- Every pesewa is recorded in a double-entry ledger that must always add up to zero
- A request that is sent twice never moves money twice
- A lost reply from a provider is never treated as a failure, but checked until there is an answer
- What the providers hold is compared with the ledger every day
- Part of a new shop's sales is held for a while, until we have checked that it is a registered business, and large payouts wait for a check

## How it works

```mermaid
flowchart TD
    B[Browser] --> W[Web app<br/>Next.js]
    W -->|"/api/v1"| A[API<br/>FastAPI]
    A --> P[(PostgreSQL<br/>data and ledger)]
    A --> R[(Redis<br/>rate limits)]
    A --> Q[[RabbitMQ]]
    S[Celery beat<br/>schedule] --> Q
    Q --> C[Celery worker]
    C --> P
    C --> X[Payment providers<br/>simulated]
    A --> X
    C --> M[Email and<br/>push messages]
```

The API is one application split into modules. Each module owns its tables, and the others only use
its `service.py`.

| Folder | What |
|---|---|
| `backend/app/auth` | People, sign-in and sessions |
| `backend/app/merchants` | Businesses, their teams and papers, and what each role may do |
| `backend/app/ledger` | The record of every pesewa |
| `backend/app/payments` | Payments, requests and refunds, and the simulated networks and card company |
| `backend/app/payouts` | Sending shops their money, and the simulated companies that do it |
| `backend/app/moneycheck` | The daily check that providers hold as much as the ledger says |
| `backend/app/notifications` | The list behind the bell, and messages on people's devices |
| `backend/app/staff` | Our own staff: signing in with an authenticator app, lost phones, finding, helping and pausing any shop, checking large payouts and the papers of businesses, changing fees and limits, holidays, the results of the money check, adding and removing colleagues, what needs a second person, the bell and the morning email, and the log of what they do |
| `backend/app/core` | Settings, database, email, limits and background tasks |
| `web` | The web app: dashboard, checkout and receipts |

**Built with** Python 3.13, FastAPI, SQLModel, PostgreSQL 16, Redis, RabbitMQ and Celery, and with
TypeScript, Next.js 16, React 19 and Tailwind CSS 4. It all runs in Docker.

## Get started

You need [Docker](https://docs.docker.com/get-docker/) with Compose, and `make`.

1. Get the code:

   ```bash
   git clone -b nextgen-pay https://github.com/eyramP/nextgen-pay.git
   cd nextgen-pay
   cp .envs/.env.example .envs/.env.local
   ```

2. Fill in these settings in `.envs/.env.local`. The rest can stay empty on your own computer.

   | Setting | Value |
   |---|---|
   | `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | Anything you like |
   | `DATABASE_URL` | `postgresql+asyncpg://USER:PASSWORD@postgres:5432/DB`, with the same three values |
   | `JWT_SECRET_KEY`, `SIGNING_KEY`, `ENCRYPTION_KEY` | Three different random values of at least 32 characters |
   | `MAIL_FROM`, `SUPPORT_EMAIL` | Any address, such as `hello@example.com` |
   | `CELERY_FLOWER_USER`, `CELERY_FLOWER_PASSWORD` | Anything you like |

3. Start everything:

   ```bash
   make build
   ```

4. Open http://localhost:3000 and sign up. The email to finish signing up, and each sign-in code, arrive
   at http://localhost:8025.

5. Open **Get paid**, follow the shop's link and pay with a number that ends in `0000`. The payment
   appears on **Home** by itself.

| Address | What |
|---|---|
| http://localhost:3000 | The web app |
| http://localhost:8025 | Emails the app sent |
| http://localhost:8000/api/v1/docs | The API's documentation |
| http://localhost:5555 | Background tasks |

## Commands

| Command | What it does |
|---|---|
| `make build` | Builds and starts everything |
| `make down` | Stops it, and keeps the data |
| `make logs` | Follows the logs |
| `make test` | Runs the backend tests on a throwaway database |
| `make lint` | Checks the code style and types |
| `make ledger` | Shows the money held, owed and earned, and whether it balances |
| `make payday` | Sends the next payouts at once |
| `make practice` | Fills a practice shop to show the staff pages with |
| `make phone` | Opens the app to a phone on the same Wi-Fi |

`make test` and `make lint` run outside Docker and need Python 3.13 and Node.js 24:

```bash
python3.13 -m venv venv
venv/bin/pip install -r backend/requirements-dev.txt
npm --prefix web ci
```

GitHub runs the same checks on every push to `nextgen-pay`, and also builds the web app and looks for
packages with known security problems.

## Guides

- [Trying payments and payouts](docs/testing-payments.md): numbers and test cards for every outcome
- [Setting up notifications](docs/notifications.md): connecting your own Firebase project
- [Our own staff](docs/staff.md): adding and removing someone, signing in with an authenticator app, a lost phone, helping or pausing a shop, checking businesses and large payouts, changing fees and limits, holidays and the money check, what needs a colleague, the bell and the morning email, and who did what
- [Running NextGen Pay](docs/running.md): on a phone, the daily money check, and putting it online
- [Rules for working on the code](AGENTS.md)

## Security

- Passwords are hashed with Argon2, and signing in also needs a code sent by email
- Our own staff need a code from an authenticator app instead, and what they do is kept in a log that
  the database refuses to change
- Sessions are kept in cookies that scripts on the page can't read
- Card numbers never reach our servers, and phone numbers are shown only in part
- Each role in a team can do only what it needs, and other shops' data looks as if it doesn't exist
- Sign-in, payments and payout accounts have limits on how often someone can try

## Planned

- Fraud checks, and a console for our own staff
- USSD and more ways to pay
- An API and keys for developers
- Inviting a team
- Connecting real providers, once the company has its licence

## Licence

No open-source licence has been given, so all rights are reserved. You can read the code here, but
please ask before you use it.
