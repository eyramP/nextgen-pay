# 03: Open the exact payment

**What to build:** Pressing a payment or a failed refund, in the bell or on a phone or computer, opens Payments with that payment at the top and its details open, even if it is weeks old.

**Blocked by:** 02 (Payouts, refunds and the payout account)

**Status:** done

- [x] A payment that is not in the list yet is loaded on its own and is not shown twice
- [x] A failed refund opens the payment it belongs to, and can be tried again from there
- [x] The list below keeps updating and filtering as before, also with more than one shop
- [x] Someone who may not see the payment is told so and sees the usual list; another shop's payment looks the same as one that doesn't exist
- [x] Someone who is signed out signs in first and then lands on the payment
- [x] The address holds only the payment's id
- [x] A half-filled refund on an open page is never lost by pressing a notification on a device
