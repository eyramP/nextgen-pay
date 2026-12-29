# 04: Hold 10% for new shops

**What to build:** For a shop's first 30 days, 10% of its share of each payment is held for 7 days. The Payouts page shows how much is held, why, and until when.

**Blocked by:** 02 (Get paid at 7:00 am)

**Status:** ready-for-agent

- [ ] The 30 days start at the shop's first paid payment; the held amount is fixed when a payment is paid
- [ ] Held money is left out of payouts and goes out in the first payout after its 7 days
- [ ] "Registered business" shops are held too
- [ ] Payments made before this ticket have no hold
- [ ] Past payouts show what was held back and released, and their parts still add up
- [ ] `make payday` releases holds that are due by the payday it acts out
- [ ] The percentage, 30 days and 7 days are settings
