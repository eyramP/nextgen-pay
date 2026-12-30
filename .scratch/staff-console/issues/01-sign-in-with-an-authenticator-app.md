# 01: Sign in with an authenticator app

**What to build:** Staff sign in with their password and a code from an authenticator app, and land on
the staff pages. The first time, they set the app up with a QR code and get 10 backup codes. Everyone
else sees a page that doesn't exist.

**Blocked by:** None (can start immediately).

**Status:** ready-for-agent

- [ ] After the right password, staff without an authenticator get an emailed code, then set the app
  up by QR code or by typing its key, and confirm it with a first code. Until then nothing else of the
  console opens
- [ ] 10 backup codes are shown once. Each works once, for signing in only
- [ ] With an authenticator, staff are asked for its code and get no email. A used, old or wrong code
  is refused, and tries are limited
- [ ] The secret is stored encrypted and backup codes only as hashes. The key is a new line in the
  private settings file, with steps in the README, and the app says clearly when it is missing
- [ ] Resetting the password by email doesn't skip or remove the authenticator
- [ ] Existing staff sessions end with the migration. Shop teams sign in as before
- [ ] Someone who isn't staff gets a 404 from the staff API and the usual not-found page. Staff who
  open the shop dashboard go to the staff pages
- [ ] The staff pages have their own menu, are marked "Staff", and show the banner about simulated
  payments
- [ ] The activity log exists: signing in, failed tries, setting up and backup codes are saved in the
  same commit as what happened, and the database refuses to change or delete lines
- [ ] Tried with a real authenticator app
