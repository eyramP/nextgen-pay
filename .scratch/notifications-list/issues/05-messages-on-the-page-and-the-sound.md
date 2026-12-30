# 05: Messages on the page, and the sound everywhere

**What to build:** When something happens while a person is on any dashboard page, a small message says so, whatever the phone, computer or browser hides. The payment sound plays on every page.

**Blocked by:** 02 (Payouts, refunds and the payout account), 04 (The full list and the settings)

**Status:** done

- [x] A message shows for about 6 seconds, one at a time; more at once become "3 new notifications", and pressing that opens the list
- [x] A problem stays until it is closed, and every message can be closed
- [x] Older ones don't show as messages when a page opens
- [x] It never covers a field in use or takes the keyboard away, and a screen reader hears it once
- [x] The sound plays for payments only, once, on every dashboard page, if the person turned it on
- [x] The sound switch moves from Home to the settings, and works without Firebase
- [x] Home still updates and highlights new payments, without a second announcement or sound
