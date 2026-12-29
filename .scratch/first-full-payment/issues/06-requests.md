# 06: Ask for an exact amount once

**What to build:** The owner enters an amount and an optional note and gets a code and link that can be paid once.

**Blocked by:** 04 Show and print the shop's QR code

**Status:** done

- [x] The customer cannot change the amount
- [x] Two customers paying at once: only one is charged, and the other is told it is already paid
- [x] A failed attempt leaves the request open
- [x] It stops working after 24 hours or when cancelled, with a clear message
- [x] The owner sees whether it is waiting, paid, expired or cancelled
- [x] Cashiers can make and cancel requests
