# 06: Refund a payment

**What to build:** The owner or an admin refunds all or part of a payment to the wallet or card it came from. The customer's receipt shows "Refunded".

**Blocked by:** 04 (Hold 10% for new shops)

**Status:** ready-for-agent

- [ ] A second screen shows what the customer gets, that our fee is not returned and what leaves the balance
- [ ] Works up to 90 days after the payment; the least is GHS 1, or what is left if less; all refunds together never exceed the payment
- [ ] Refused with a clear message when the balance is too low; held money can be used, money in a payout can't
- [ ] Tapping twice, repeating or refunding many at once never refunds too much or takes a balance below zero, also while a payout starts
- [ ] A lost answer is checked again with the same reference; a failed refund returns the money and is not shown to the customer as refunded
- [ ] A partial refund lowers that payment's hold in proportion and a full one ends it
- [ ] The payment stays paid, still counts to the daily limit, and its request stays closed
- [ ] The payment's details show each refund, its state and who made it; the receipt shows the amount and date, but nothing private to the shop
- [ ] Cashiers and developers see that a payment was refunded but can't refund; another shop's payment gives a 404
- [ ] Refunds are labelled as simulated and don't happen in production; `make ledger` balances
