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
| `backend/app/ledger` | The record of every pesewa. `make ledger` shows whether it balances |
| `backend/app/moneycheck` | The daily check that providers hold as much as the ledger says |
| `backend/app/payments` | Payments, and the simulator that stands in for the mobile money networks and the card company |
| `backend/app/payouts` | Sending shops their money, and the simulator that stands in for the companies that do it |
| `backend/app/staff` | Access for our own staff |
| `backend/app/core` | Settings, database, email, limits and background tasks |
| `web` | The Next.js app |

## Trying payments

Every payment is simulated. Sign in, open **Get paid** and pay from the
shop's link as a customer would. **Ask for an exact amount** there makes a code that
works once, for 24 hours. The end of the phone number decides what happens:

| Number ends in | What happens |
|---|---|
| `0000` | Pays after a few seconds |
| `0001` | The customer declines |
| `0002` | Not enough money |
| `0003` | No answer, fails after two minutes |
| `0004` | Pays after a minute |
| `0005` | The network's reply is lost, but the customer pays |
| `0006` | The request never reaches the network, fails after about a minute |
| anything else | Waits for Approve or Decline on the simulated phone, for two minutes |

**Card** opens the simulated card company's page. It has test cards to choose from and
nowhere to type a number:

| Card | What happens |
|---|---|
| Visa ending `4242`, Mastercard ending `4444` | Pays |
| Visa ending `0002` | Declined |
| Mastercard ending `9995` | Too little money |
| None within two minutes | Fails |

## Trying payouts

Shops are paid at 7:00 am, Ghana time, on working days, for everything up to midnight. Add an account
under **Payouts**, take a payment of more than GHS 10, then run `make payday` to send the next payouts
at once. Payouts are simulated too. The end of the account number decides what happens:

| Number ends in | What happens |
|---|---|
| `0001` | The account can't receive it. The money goes back to the balance, and payouts stop until the owner uses the account again |
| `0002` | Something goes wrong at the company, and the money goes back too |
| `0004` | Arrives after a minute |
| `0005` | The company's reply is lost, but the money arrives |
| `0006` | Never reaches the company, goes back after about a minute |
| `0007` | No clear answer, so it stays on its way |
| `0009` | No such account, so it can't be added |
| anything else | Arrives after a few seconds |

An owner or admin refunds a paid payment from its details. The pesewas of a refund decide what happens:

| Refund ends in | What happens |
|---|---|
| `.91` | The wallet or card can't receive it, and the money goes back to the shop |
| `.92` | Something goes wrong at the company, and the money goes back too |
| `.94` | Arrives after a minute |
| `.95` | The company's reply is lost, but the money arrives |
| `.96` | Never reaches the company, goes back after about a minute |
| `.97` | No clear answer, so it stays on its way |
| anything else | Arrives after a few seconds |

In a new shop's first 30 days, 10% of each payment is held for 7 days, so the first payouts are smaller
than the sales. **Payouts** shows how much is held and until when.

Payouts of more than GHS 20,000 wait for a check, which our staff can't do yet. To try it with less, set
`CHECK_PAYOUTS_ABOVE` to a lower amount in pesewas in `.envs/.env.local`.

`make holidays` lists the days without payouts. The dates for 2027 are what to expect, not the
government's own list. Correct them when it announces them:

```bash
make holidays args="add 2027-03-11 Shaqq Day"
make holidays args="remove 2027-03-10"
```

A changed payout account starts after 24 hours. `make payday` acts as if the next payout morning had
come, so it uses the new account early when its 24 hours are over by then.

An error is logged from 1 December while the next year has none.

## Notifications

People can get a message on their phone or computer when a payment, payout or refund needs their
attention, and customers can follow their own payment from its receipt. It goes through Google's
Firebase, which is free for this. Without the settings below the buttons stay hidden and everything
else works the same.

Do this once, at https://console.firebase.google.com:

1. Create a project. It doesn't need Google Analytics.
2. In the project's settings, on the **General** tab, add a **Web** app. You don't need Firebase
   Hosting. It shows a `firebaseConfig` block. Don't paste the block itself: Docker can't read it.
   Copy these values to `.envs/.env.local`, each on its own line like `FIREBASE_PROJECT_ID=my-project`,
   without a comma:

   | Firebase | `.envs/.env.local` |
   |---|---|
   | `projectId` | `FIREBASE_PROJECT_ID` |
   | `apiKey` | `FIREBASE_API_KEY` |
   | `appId` | `FIREBASE_APP_ID` |
   | `messagingSenderId` | `FIREBASE_SENDER_ID` |

3. On the **Cloud Messaging** tab, under **Web Push certificates**, choose **Generate key pair**. Copy
   the long value to `FIREBASE_VAPID_KEY`.
4. On the **Service accounts** tab, choose **Generate new private key**. It downloads a file. Copy its
   `client_email` to `FIREBASE_CLIENT_EMAIL`. Copy its `private_key` to `FIREBASE_PRIVATE_KEY`, with the
   double quotes, on one line, and with every `\n` in it. Then delete the file.
5. Run `make build`, sign in at http://localhost:3000 and open **Notifications** on Home.

The private key lets anyone send messages as you. Keep it only in `.envs/.env.local`: not in git, an
email or a chat. If it gets out, delete it in the Google Cloud console, under the service account's
keys, and make a new one. The other values are public.

Browsers only allow notifications on a secure address, so they work on this computer and online, but
not through `make phone`. On an iPhone the site has to be added to the Home Screen first. The page
explains how.

## The daily money check

Each day from 6:00 am, Ghana time, we ask the providers how much money they hold and compare it with
our ledger. Payments, refunds and payouts still under way are left out. A difference is logged as an
error every day until it is solved, and `make ledger` shows it at any time. Nothing is corrected by
itself and payouts go on, so a person has to find out what happened.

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

## Putting it online

Set `SITE_URL` for the web app to the public address, such as `https://pay.example.com`. The QR codes
use it, whatever address the owner opened.

A web server must sit in front. It has to send `/api/v1` straight to the API and set
`X-Forwarded-For` itself, and `FORWARDED_ALLOW_IPS` must hold its address. Next.js trusts any address
a visitor claims, so without this the sign-in and payment limits can be dodged.
