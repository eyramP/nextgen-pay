# 10: Notifications for customers

**What to build:** A customer presses "Tell me about this payment" on the receipt and hears when it is paid, not paid or refunded.

**Blocked by:** 09 (Notifications for the shop's team)

**Status:** done, tried with stand-ins for Google (see ticket 09 for the real Firebase project)

- [x] Works without an account and only for that one payment
- [x] Each result is sent once, however often the provider repeats it
- [x] Pressing the notification opens the receipt
- [x] The customer can turn it off on the receipt
- [x] The device is forgotten once the payment can no longer be refunded
- [x] No advertising and nothing private in the text; simulated ones say so
- [x] Attempts to register devices are limited per visitor
