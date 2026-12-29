# 01: Add a payout account

**What to build:** The owner adds the wallet or Ghanaian bank account their money should go to, sees the holder's name, and confirms with a code sent by email. A new Payouts page shows the account.

**Blocked by:** None (can start immediately)

**Status:** done

- [x] The owner chooses MTN, Telecel, AT or a bank from a list, enters the number, and sees the holder's name before confirming
- [x] Simulated names say they are simulated; an account that can't be found gives a clear message
- [x] The code works only for this account and this change, expires, allows few tries, and a sign-in code doesn't work in its place
- [x] Name checks and codes are limited per person
- [x] The first account can be used at once
- [x] The number is partly hidden in the API, on screen, in emails and in logs
- [x] Admins see the account but can't change it; cashiers and developers don't see the page or its menu link; another shop's account gives a 404
- [x] Home reminds an owner without an account that their money is waiting
