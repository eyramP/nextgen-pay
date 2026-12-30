# Trying payments and payouts

Everything is simulated, so any outcome can be tried without real money. The numbers and amounts below
decide what happens.

## Payments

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

## Payouts, refunds and holidays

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
than the sales. **Payouts** shows how much is held and until when. This ends once our staff have approved
the shop as a registered business.

Payouts of more than GHS 20,000 wait until finance or an admin has checked them, and above GHS 100,000
two of them have to, or one admin. To try it:

1. Set `CHECK_PAYOUTS_ABOVE`, and `TWO_CHECKS_ABOVE` for two people in finance, to lower amounts in pesewas in
   `.envs/.env.local`, and run `make build`.
2. Take payments for more than that, and start a payout.
3. Sign in as finance or an admin ([how to add one](staff.md)). The payout is under **To do**. Approve it
   with a new code from the authenticator app, or refuse it with a reason.

`make holidays` lists the days without payouts. The dates for 2027 are what to expect, not the
government's own list. Finance and admins correct and confirm them in the [staff console](staff.md#holidays).
The command does the same from the server, only for days from tomorrow on, and is in the log as such:

```bash
make holidays args="add 2027-03-11 Shaqq Day"
make holidays args="remove 2027-03-10"
```

A changed payout account starts after 24 hours. `make payday` acts as if the next payout morning had
come, so it uses the new account early when its 24 hours are over by then.

An error is logged from 1 December while the next year has none.
