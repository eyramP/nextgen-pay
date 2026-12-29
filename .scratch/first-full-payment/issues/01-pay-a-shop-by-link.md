# 01: Pay a shop from its link

**What to build:** A customer opens a shop's permanent link, types an amount, chooses a mobile money network, approves on the simulated phone and sees a receipt. The money is in the ledger.

**Blocked by:** None (can start immediately)

**Status:** done

- [x] Every existing and new shop has its own code; an unknown code shows a friendly "not found" page
- [x] The page shows the shop's name, amount, optional note, network and phone number, and nothing else about the shop
- [x] Approve, Decline and no answer each end in the right screen, with a way to try again
- [x] Refreshing, going back or tapping Pay twice charges once
- [x] Attempts are limited per visitor and per phone; unpaid ones expire after two minutes
- [x] The special test numbers still work by themselves
- [x] "Simulated payment" shows on every screen, and the approve and decline calls do not exist in production
- [x] `make ledger` balances
