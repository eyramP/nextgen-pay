# First full payment

Phase 4 of NextGen Pay. Agreed 2026-12-29. **Status:** tickets approved 2026-12-29.

## Problem

A shop can have an account, but nobody can pay it. The owner has nothing to show a customer, and no
way to see that money arrived before handing over the goods.

## Solution

The shop shows a QR code or sends a link. The customer opens it on any phone, without an account, and
pays by simulated mobile money or card. Within about five seconds the payment appears on the shop's
dashboard.

## User stories

**Customer**
1. I scan a shop's code and see the shop's name, so I know who I am paying.
2. I type the amount for a shop code; for a request, the amount is already there and cannot change.
3. I can add an optional note about what I bought.
4. I pay with MTN, Telecel or AT by giving only my phone number.
5. I approve or decline on a "Simulated phone" that never asks for a PIN.
6. I can choose a card and pick a ready-made test card on a page that belongs to the card provider.
7. I see clearly whether I paid, am still waiting, or it failed and why, and I can try again.
8. If I refresh, go back or tap twice, I am charged once.
9. I get a receipt page I can save.
10. I always see that the payment is simulated.

**Owner and team**
11. I have one permanent shop code that I can show or print.
12. I can make a request for an exact amount, share it as a code or link, and cancel it.
13. I see new payments within about five seconds without refreshing, briefly highlighted.
14. I can turn on a sound for new payments. It is off to begin with.
15. I filter by today, last 7, 30 or 90 days, or last 12 months, and see the total and the payments.
16. Below that I see a small calendar of the month's sales. Tapping a day shows that day. Arrows go to
    earlier months, back to the first sale.
17. As a new shop with no payments, I see how to get my first one instead of empty boxes.
18. I can page through all payments and open one to see its details.
19. As a cashier I can use shop codes and requests and see payments, but not the balance.
20. When I sign up I say whether I am just me or a registered business.

## Decisions

- **Pages**: Home, Payments and Get paid in the menu; a bar at the bottom on phones.
- **Home, in this order**: period filter with its total and number of payments, latest payments, then
  the small calendar, shown only once the shop has had a payment. Buttons to take a payment and show
  the code stay near the top.
- **Totals** count paid payments by the day they were paid, in Ghana time. Pending and failed ones are
  listed but not counted. The amount shown is what customers paid; the fee is shown on each payment.
- **Live** means the page asks for changes every five seconds while it is open and visible.
- **Shop code**: a short random code without letters that look alike. It is not the merchant's ID.
- **Requests** work once, last 24 hours and can be cancelled. A failed attempt leaves one open; two
  attempts at once can never both be paid.
- **Public API**: shows only the shop's name, the amount, the note and the state of the customer's own
  payment. The receipt address contains the payment's random ID. Phone numbers are partly hidden there.
- **Phone numbers** are partly hidden for the shop too, like "024 ••• 3456", in the API and not only on
  the screen.
- **Strangers**: attempts are limited for each visitor and each phone number, and unpaid ones expire
  after two minutes, so nobody can use up a shop's daily limit.
- **Limits**: a customer over the shop's limit is told the shop cannot take that amount. The shop's
  limits are not shown to them.
- **Simulator**: an ordinary phone number now waits for Approve or Decline. The special test numbers
  still answer by themselves. Its approve, decline and card pages do not exist in production.
- **Cards**: only the brand and last four digits are saved, and only from the provider's side. There is
  no field for a card number anywhere.
- **Sign-up kind** is saved, but limits stay at the individual level until staff approve in phase 6.
- **Money** still moves only through the existing payment result and ledger code.

## Testing

- One seam: the HTTP API, with the existing test client, throwaway database and Redis. Results are read
  back through the API, plus the existing check that every paid payment is in the ledger once.
- Money tests cover repeats, many at once, refresh in the middle and late answers.
- Every ticket is tried in a browser at phone and desktop width, light and dark, by keyboard.

## Not included

Refunds, payouts, the cashier screen, team invitations, fraud checks, documents for businesses, text or
email receipts, custom date ranges, sales charts, the national QR code, and public hosting.
