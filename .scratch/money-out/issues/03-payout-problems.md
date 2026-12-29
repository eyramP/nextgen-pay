# 03: When a payout doesn't go through

**What to build:** A failed payout returns to the balance and the owner learns why. Large payouts wait for a check.

**Blocked by:** 02 (Get paid at 7:00 am)

**Status:** ready-for-agent

- [ ] The money is back in the balance once, however often the failure is reported
- [ ] The Payouts page and Home give the reason in plain words; the owner gets an email
- [ ] When the account is the problem, payouts stop until the owner confirms it again or uses another; any other failure is tried again on the next working day as a new payout
- [ ] A payout the provider has never heard of counts as not sent only after the same wait as payments
- [ ] If the provider changes its answer later, no money moves and it is reported for a person
- [ ] A payout above GHS 20,000 shows "Waiting for a check", is not sent, keeps its money set aside and emails the owner; exactly GHS 20,000 is sent
- [ ] Admins see the messages on Home; cashiers and developers don't
