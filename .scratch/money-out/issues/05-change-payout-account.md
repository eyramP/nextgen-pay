# 05: Change the payout account safely

**What to build:** The owner can switch to another account. It starts after 24 hours, so a thief can't redirect the next payout at once.

**Blocked by:** 03 (When a payout doesn't go through)

**Status:** done

- [x] Changing needs the holder's name shown and an emailed code, as for the first account
- [x] Payouts go to the old account until the 24 hours are over; the page shows both and when the new one starts
- [x] The owner gets an email about the change that doesn't show the full number
- [x] The owner can cancel the change; asking for another one replaces it and starts the 24 hours again
- [x] Once a different account is in use, payouts stopped by an account problem start again
- [x] A payout already sent still finishes on the account it was sent to
- [x] Changes made at once, or during a payout, never leave two accounts in use
