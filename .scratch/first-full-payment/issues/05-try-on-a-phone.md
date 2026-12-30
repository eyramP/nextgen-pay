# 05: Try it on a real phone

**What to build:** `make phone` opens only the web app to phones on the same Wi-Fi, and QR codes use the right address.

**Blocked by:** 04 Show and print the shop's QR code

**Status:** built, to try on a real phone

- [ ] A phone on the same Wi-Fi can scan the code, pay and see the receipt (works in Chrome acting as a phone; still to try on a real one)
- [x] The API, database, inbox and other tools stay closed to the network
- [x] Nothing is open unless the command is run, and `make down` closes it
- [x] The README explains it
