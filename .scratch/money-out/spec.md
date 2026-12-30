# Money out

Phase 5 of NextGen Pay. Agreed 2026-12-29. **Status:** tickets approved 2026-12-29.

## Problem

Shops can take payments, but the money stays with us. An owner cannot get it into their wallet or bank,
see when it will come, or give a customer their money back. Nobody hears about anything unless they
have the app open.

## Solution

Every working day at 7:00 am, each shop is paid what it earned before midnight, without pressing
anything. Owners and admins see what is coming, what is held and what was sent, and can refund a
payment. Emails and optional push notifications tell people what needs their attention. No real money
moves: payouts and refunds are simulated and say so.

## User stories

**Payout account**
1. As an owner, I add one payout account, an MTN, Telecel or AT wallet or a Ghanaian bank account, so I
   can be paid.
2. As an owner, I see the holder's name and confirm it, so I don't pay a stranger by mistake.
3. As an owner, I confirm the account with a code sent to my email, so someone using my phone cannot
   take my money.
4. As an owner, I get an email when the account changes, so I can act if it wasn't me.
5. As an owner, I see that a new account starts after 24 hours and which one is used until then. My
   very first account has no wait.
6. As an admin, I see which account is used, with its number partly hidden, but cannot change it.

**Payouts**
7. As an owner, I am paid at 7:00 am every working day, so I can check it when I get to work.
8. As an owner or admin, I see the amount and day of the next payout.
9. As an owner or admin, I see how much is held, why, and when it is released.
10. As an owner or admin, I see past payouts, and open one to see how its amount was made up and which
    payments it covers.
11. As an owner without an account, I can still sell. My money waits, Home reminds me, and all of it
    goes out on the first working day after I add an account.
12. As an owner, when less than GHS 10 is ready, I see that it waits and is added to the next payout.
13. As an owner, when a payout fails, the money is back in my balance and I learn why, on Home and by
    email.
14. As an owner, when my account is the problem, payouts stop until I fix it. Otherwise it is tried
    again on the next working day.
15. As an owner, I see "Waiting for a check" on a payout above GHS 20,000, and get an email.
16. As a cashier or developer, I don't see balances or payouts.

**Refunds**
17. As an owner or admin, I refund all or part of a payment for up to 90 days after it was paid.
18. Before confirming, I see what the customer gets, that our fee is not returned, and what it takes
    from the balance.
19. I can refund the same payment more than once, but never more than was paid.
20. When the balance is too low, I am told so and nothing happens.
21. If I tap twice or lose my connection, the customer is refunded once.
22. When a refund fails, the money is back in the balance and I am told.
23. As an owner, my sales totals stay as they were, and refunds have their own line on the day they
    were made.
24. As a customer, I get my money on the wallet or card I paid with, and never less because of a fee.
25. As a customer, my receipt shows "Refunded" with the amount and date.
26. As a cashier or developer, I see that a payment was refunded, but cannot refund.

**Push notifications**
27. As an owner or team member, I turn notifications on with a button, and am never asked before that.
28. I switch each kind on or off for myself.
29. As an iPhone user, I am shown how to add the site to my Home Screen first.
30. As a customer, I press "Tell me about this payment" on my receipt, and hear only about that payment:
    paid, not paid or refunded.
31. I press a notification and land on the right page, signing in first if needed.
32. When I sign out, that device gets nothing more.
33. When I refuse, or my browser cannot do it, everything else works the same.

**Us**
34. We never spend shops' money: only our fees are ours.
35. Every day we compare what providers hold with what we owe, and a difference is reported.
36. We update the list of public holidays without changing code.
37. For a demo, `make payday` sends the next payouts at once, with accounts that succeed, fail or give
    no clear answer.

## Decisions

**Structure**
- A new payouts module owns payout accounts, payouts and holidays. Refunds belong to the payments
  module. A new notifications module owns devices and choices. Other modules use only their services.
- Existing permissions are enough: only the owner may manage payouts; owner and admin may refund and
  see balances. Seeing payouts uses the permission to see the balance.
- Nothing is paid out or refunded in production, the same as payments today.

**Money**
- The ledger gets one new kind of account: money on its way out. Starting a payout or refund moves the
  money there from the shop. Success moves it on to the provider's account; failure moves it back.
  Each step has its own key, so it can only happen once.
- Payouts, refunds and changes to a payout account lock the merchant, so two at once cannot spend the
  same money. A balance never goes below zero.
- A payout or refund is saved before the provider is asked. A lost answer is not a failure: it is
  checked again, with the same reference, until the provider answers. It is only treated as never
  sent when the provider says it has never heard of it, after the same wait as payments.
- If a provider changes its answer after a success or failure, nothing moves. It is reported for a
  person to look at.

**What is ready to pay out**
- The balance, less payments that arrived after midnight, less what is held. If refunds have used up
  part of it, less is paid, never more than the balance.
- **Hold**: 10% of the shop's share (after our fee) of each payment in the 30 days from its first paid
  payment, until 7 days after that payment. The amount is fixed when the payment is paid. A refund
  lowers it in proportion, and a full refund ends it. "Registered business" shops are held too until
  staff can check them. The percentage, 30 days and 7 days are settings.
- **Amount shown**: each payout saves how it was made up: sales, fees, refunds, held back, released,
  and left over or returned from before. These add up to its amount, and don't change later.

**When**
- Ghana time, which is UTC. Working days are Monday to Friday except the listed holidays. At 7:00 the
  money from before that midnight goes out. If the system was down it goes as soon as it is back that
  day.
- A shop gets at most one payout for each payday, enforced by the database, however often the job runs.
- Holidays are kept in the database, start with Ghana's list for 2027, and are changed with a command
  until the staff console exists. A missing next year is reported in good time.
- `make payday` acts as if the next payout morning had come, including money that arrived today and
  holds due by then. It refuses to run in production.
- Payouts of more than GHS 20,000 are set aside as "Waiting for a check" and are not sent. Their money
  can't be refunded from. Approving them comes in phase 6.
- After a failure caused by the account, no payouts start until a different account is in use or the
  owner confirms the same one again. The money waits in the balance.

**Payout account**
- One in use and at most one waiting for its 24 hours. At 7:00 the one in use then is paid. Asking for
  another change replaces the waiting one and starts the 24 hours again. The owner can cancel it.
- The holder's name comes from the provider, is saved with the account and is not compared with the
  owner's name. Simulated names say they are simulated.
- The code is for this change and this account only, expires, allows few tries and is never the
  sign-in code. Name checks and codes are limited per person.
- Account numbers are partly hidden in the API, emails and logs, not only on the screen.

**Refunds**
- A refund is its own record. The payment stays paid and shows how much was refunded, so sales totals
  and the shop's daily limit don't change, and a refunded request stays closed.
- Refunds that are under way count toward the most that can be refunded; failed ones don't. The least is
  GHS 1, or whatever is left if that is less.
- Our fee on the payment is kept and no other fee is charged. For a full refund the shop is out the fee.
- The refund goes back through the original payment, never to a number someone types. Held money may be
  used; money already in a payout may not.
- It needs a second confirming screen, but no code, and can't be cancelled. The person who made it is
  saved.

**Screens**
- "Payouts" joins the menu for owners and admins. It shows the next payout, held money, past payouts
  and the account. Refunding starts from a payment's details.
- Home shows a refunds line for the period, and messages for no account, a failed payout or refund, and
  a payout waiting for a check. Cashiers and developers don't see the messages.
- Failed payouts and refunds give their reason in plain words.

**Emails** go to the owner only: account changed, payout failed, payout waiting for a check.

**Push notifications**
- Built last, with Firebase. They add to emails and the app and never replace them.

| Kind | Who |
|---|---|
| Payment received | Owner, admins, cashiers |
| Payout sent | Owner, admins |
| Payout failed or waiting for a check | Owner |
| Payout account changed | Owner, cannot be switched off |
| Refund failed | Owner, admins |

- Choices belong to one person in one shop, and all start on once that person turns notifications on.
  The role is checked when sending, so someone who left the team gets nothing.
- "Cannot be switched off" means inside our app. The phone or browser can still block it, so the email
  always goes too.
- The text is short, like "GHS 50.00 received": no names, phone numbers, card digits or account numbers.
  Simulated ones say so. No advertising.
- Sending happens in the background after the money is saved. A failed notification never affects the
  money. Devices that Firebase says are gone are forgotten, and so are signed-out ones.
- A customer's device is linked to one payment and forgotten once that payment can no longer be refunded.
- The user makes the Firebase project and puts its private key in the private settings file. Without it,
  the buttons are not shown and everything else works.
- It needs a secure address, so it works on this computer but not through `make phone`.

## Testing

- One seam, as in phase 4: the HTTP API with the existing test client, throwaway database and Redis.
  The daily jobs are run directly, as the check on pending payments already is, with a chosen time.
  Results are read back through the API and the ledger totals.
- Outside companies are replaced at their edge only: the simulator for money, and a stand-in that
  collects notifications, like the existing one for emails. Tests never contact Google.
- **Money**: repeats, many at once, a refund during a payout, lost answers, late and changed answers. The
  ledger adds up to zero and no balance is below zero after each.
- **Days**: weekends, holidays, just before and after midnight and 7:00, a late start, and the 24 hours,
  7, 30 and 90 days.
- **Access**: every role, and another shop's payouts, refunds and account give a 404.
- **Migrations** go up and down on a database with payments. Payments made before this phase get no hold.
- Every screen is tried at phone and desktop width, by keyboard, in light and dark mode. Notifications
  are tried in a real browser on this computer once the Firebase keys exist.

## Not included

- Phase 6: approving payouts, card disputes, the staff console (also to add and remove holidays), fraud
  checks on names.
- Phase 7: text messages. Phase 8: trying notifications on a real phone.
- A "Pay me now" button, several accounts per shop, statement files, cancelling a refund, emails to
  customers, and real money.

## Notes

- Placeholders until the business agrees its terms: GHS 10 smallest payout, free payouts, the
  GHS 20,000 check, the hold and the 90 days. They are settings.
- The daily comparison leaves out money still under way. A difference is reported in the logs and by
  `make ledger`; it does not stop payouts until staff have a screen for it in phase 6.
- Build order: payouts, then refunds, then notifications.
