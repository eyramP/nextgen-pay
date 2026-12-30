# 08: Daily money check

**What to build:** Each day we compare what providers hold with what our ledger says they should hold, and report any difference.

**Blocked by:** 06 (Refund a payment)

**Status:** done

- [x] Payments, payouts and refunds still under way don't cause a false alarm
- [x] A real difference is reported in the logs with its amount, and by `make ledger`
- [x] Nothing is corrected by itself, and payouts are not stopped
- [x] The report has no names, phone numbers or account numbers
