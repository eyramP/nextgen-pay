# Staff console

First half of phase 6 of NextGen Pay. Fraud checks are the second half and get their own spec. Agreed
2026-12-30. **Status:** tickets approved 2026-12-30.

## Problem

Our own staff have nowhere to work. Payouts above GHS 20,000 wait for a check that nobody can do. A
registered business can't show its papers, so it keeps the low limits for individuals. A shop that
looks wrong can't be paused. Staff and public holidays are changed with commands on the server, and
nobody can look up who did what.

## Solution

Staff sign in with an authenticator app and land on a list of what is waiting for them. They find shops,
check businesses and large payouts, pause shops, change fees and limits, and keep the holidays. What
matters most needs a second person, and everything they do is kept in a log that nobody can change.
Shops hear about every decision that affects them.

## User stories

**Signing in**
1. As a staff member, I set up an authenticator app the first time I sign in, so a stolen password is
   not enough.
2. I get 10 backup codes once, each working once, so a lost phone doesn't lock me out.
3. I sign in with my password and a code from the app, and no longer wait for an email.
4. After 30 minutes without using the console I am signed out, and warned 2 minutes before.
5. I sign in again after 12 hours, even when I was busy all the time.
6. When I reset my password by email, I still need my authenticator app.
7. As an admin, I reset the authenticator of a colleague who lost it. They get an email and are signed out
   everywhere.
8. As a shop owner, I open a staff page and see the same "not found" page as for any wrong address.
9. As a staff member, I never land on the shop dashboard.

**To do**
10. As a staff member, my first page lists only what I may handle, oldest first.
11. I see a bell with how many new things are waiting, and a short message on the page when one arrives.
12. On working mornings I get one email saying how many things wait for me, without any details. When
    nothing waits, I get none.
13. I see what I asked for myself and whether a colleague has answered.

**Shops**
14. I search by shop name, shop code, the owner's email or a payment's reference.
15. I open a shop and see its details, team, balance, payments, payouts, refunds, fee, limits, business
    check and what staff did before.
16. I add a note for my colleagues that the shop never sees.
17. I see phone and account numbers only partly.
18. I can't sign in as the shop, take payments or make refunds for it.

**Pausing**
19. As compliance or an admin, I pause a shop at once: only its payouts, or its payouts and new payments.
20. I give a reason and say whether it is about fraud. If it is, the owner isn't told the reason.
21. I ask to let a paused shop continue, and a colleague approves.
22. As an owner, I get an email and see on Home that my shop is paused, and where to write if I disagree.
23. As an owner of a paused shop, I still sign in, see everything and make refunds.
24. As a cashier of a shop that can't take payments, I am told so when I try.
25. As a customer, I read that the shop can't take payments right now, before I enter anything.

**Checking a business**
26. As an owner, I send our registration number, TIN and a photo or PDF of our certificate.
27. I see whether it is being checked, approved or refused, and get an email when it is decided.
28. When it is refused, I read why and can send it again.
29. As compliance or an admin, I open the certificate, and approve or refuse it with a reason.
30. As an owner, once approved I can take GHS 10,000 per payment and 100,000 per day, and new payments are
    no longer partly held.
31. As support or finance, I see whether a business was checked, but not its papers.

**Checking a payout**
32. As finance or an admin, I see a waiting payout with its amount, how it is made up, the shop's usual
    payouts and when its account last changed.
33. I approve it and it is sent at once.
34. Above GHS 100,000, it is sent only after two different people approved.
35. I refuse it with a reason. The money goes back to the shop's balance and its payouts are paused.
36. As an owner, I hear that my payout was sent or refused.
37. As finance or an admin, I see the result of each daily money check, and a difference is on my list.

**Fees and limits**
38. As finance or an admin, I ask for another fee. As compliance or an admin, I ask for higher limits.
39. I see the old value, the new value and the reason before I approve what a colleague asked.
40. I can't approve what I asked for myself. I can take it back.
41. I lower a shop's limits at once, alone.
42. A request that nobody answered in 7 days ends by itself.
43. As an owner, I get an email when my fee or limits change.

**Holidays**
44. As finance or an admin, I see the holidays of a year, and add, rename or remove one from tomorrow on.
45. I mark a year as confirmed once the government has announced it.
46. From November I am reminded until next year's list is confirmed.

**Staff and the log**
47. As an admin, I ask to add a colleague or change a role, and another admin approves.
48. As an admin, I remove someone alone and at once. The last two admins can't be removed.
49. As an admin, I look through the activity log by person, shop, kind and date.

**Demo**
50. One command fills a practice shop with simulated sales, a large payout and a business to check.

## Decisions

**Who may do what**

| | Support | Compliance | Finance | Admin |
|---|---|---|---|---|
| See shops and payments, add notes | Yes | Yes | Yes | Yes |
| Check a business, open its papers | | Yes | | Yes |
| Pause a shop, let it continue | | Yes | | Yes |
| Check payouts, see the money check | | | Yes | Yes |
| Change the fee | | | Yes | Yes |
| Change limits | | Yes | | Yes |
| Holidays | | | Yes | Yes |
| Staff accounts, activity log | | | | Yes |

- Every staff route names its roles. Someone who isn't staff gets a 404, a staff member with the wrong
  role is told so.
- Whoever may ask for something may also approve it when a colleague asked. Finance may also ask and
  approve that payouts continue, when they were stopped by refusing a payout.

**Structure**
- The staff module owns authenticators, requests, notes, the to-do list and the activity log. Money,
  shops, payouts and holidays stay with their own modules: staff routes call those modules' services,
  so the same rules and locks apply. Business checks belong to the merchants module.
- The staff pages are part of the same website, under their own address, with their own menu.
  Someone who isn't signed in goes to the usual sign-in page.

**Signing in**
- After the right password, staff are asked for a code from the app instead of an emailed one. This is
  decided by the server. Tries are limited as they are now, and a code works once.
- Setting up an authenticator needs the password **and** an emailed code, so a stolen password can't
  register the thief's phone. Until it is done, nothing else of the console opens. The same happens after
  a reset.
- The authenticator's secret is stored encrypted, backup codes only as hashes. Backup codes are for signing
  in, never for approving.
- Ending after 30 minutes is decided by the server. The page's own regular requests, such as those for the
  bell, don't count as use; otherwise an open page would never be signed out.
- Existing sessions of staff end with this release. Shop teams keep signing in as they do now.
- A new code from the app is needed to approve a payout, a request for a second person, or a business, and
  to remove a colleague or reset their authenticator. It counts for that one action.

**Requests for a second person**
- One kind of record for all of them: a fee, higher limits, letting a shop continue, adding staff and
  changing a role. It holds the old value, the new value, the reason and who asked.
- Approving checks everything again: that the approver is someone else, that both still have the right
  role, that it isn't older than 7 days, and that the old value is still the current one. It makes the
  change and closes the request in one commit, so two approvals at once change it once.
- A shop has at most one open request of each kind. Refusing one needs a reason.
- If either limit goes up it needs a second person. If none goes up it doesn't. The limit per day can't be
  lower than the one per payment.
- A new fee counts for payments started afterwards. The fee of earlier ones never changes.
- When someone is removed or loses the role for it, their open requests and approvals end.

**Pausing**
- A shop has one of three states: normal, payouts paused, or payouts and new payments paused. Changing it
  locks the shop, so it can't cross with a payout or payment that is starting.
- What was already started goes on: customers who were asked can still pay, and payouts on their way
  arrive. A waiting payout can't be approved while payouts are paused.
- Money that comes in stays in the balance, and is paid with the next payout once the shop continues.
- Staff see on the form whether the owner will read the reason. Without the fraud mark, they do.

**Checking a business**
- Only the owner sends the papers, one set at a time. An individual who registered later may send them too,
  and becomes a business when approved.
- Approving gives the standard business limits, never lowers higher ones, and ends the 10% hold for
  new payments. What was already held is released on its own day. It needs one person, because the papers
  are the reason; any other rise needs two.
- A photo or PDF of up to 5 MB. The kind of file is found from its content, not its name.
- Files are encrypted before they are stored, in our own database, so they are in the same commit and the
  same backups as the record. They never go to Cloudinary, whose unused code, package and settings are
  removed.
- The API sends a file only to compliance and admins, saves in the log that it was opened, and tells the
  browser not to keep it or run anything in it. Its address holds only its id.
- Files of refused papers are deleted after 90 days. The decision and its reason stay.
- The encryption key is a new line in the private settings file. Without it, the app says so when it starts.

**Checking a payout**
- Approving sends it to the shop's account in use at that moment, which the approver sees partly hidden. If
  the account changed after the page was opened, or after a first approval, approvals start again. If
  the account is stopped or missing, it can't be approved.
- The wait for a check can take days. When the provider is asked is saved separately, so a payout isn't seen
  as lost, and its money returned, because it was made long ago.
- Refusing puts the money back through the ledger, like a payout that failed, with "refused by us" as its
  reason, and pauses payouts in the same commit.
- Two people above GHS 100,000 is a setting, like the GHS 20,000 now.
- The daily money check keeps only reporting. A difference, and money under way for more than a day, are on the
  to-do list; they don't stop payouts by themselves.

**Holidays**
- Only days from tomorrow on can change, so a payout morning never changes while it runs. One person
  is enough.
- Each year is "expected" or "confirmed". The list for 2027 starts as expected. Changing a confirmed year is
  possible and logged.
- The command stays for now and is logged as made on the server.

**Activity log**
- Every change by staff, every shop page and certificate opened, every search, and staff signing in, also
  when it failed. Each line has who, what, which shop, when and the reason.
- A change and its line are saved in one commit. A page or file is only shown once its line is saved.
- The database refuses to change or delete lines, as it does for the ledger. They are kept 6 years. Nothing
  removes them yet, as none is that old.
- No codes, passwords, phone numbers, account numbers or file contents. An email that was searched for is
  partly hidden.

**To do, bell and emails**
- Waiting: payouts to check, businesses to check, requests of colleagues, a difference in the money
  check, and holidays to confirm. Something that is done is gone from everyone's list.
- The list is read from the records themselves, so it can't disagree with them. The bell counts what arrived
  since the person last opened it, for their role now.
- The morning email goes out once each working day at 8:00, in the background.
- Shops hear through what exists: the bell and an email to the owner. New are: shop paused, shop continues,
  business approved, business refused, payout refused, fee or limits changed. The message on a phone's
  locked screen never holds a reason.

**First admins**
- The existing command adds the first two admins. After that it refuses in production, so nobody skips the
  second person. On a computer for trying things out it keeps working.
- If no admin can sign in any more, a command on the server resets one authenticator, and is logged.

**Screens**
- The same teal and white, but more compact, with tables, and always marked "Staff". Made for a computer
  first. On a phone tables become cards, nothing scrolls sideways and tap targets are at least 40px.
- The banner about simulated payments is on the staff pages too.
- Search needs 3 letters and shows 25 at a time. It sends its text in the request, never in the
  address.

**Demo command**
- Fills one practice shop, clearly named and labelled as simulated, and can be run again. It refuses to
  run in production. Fraud adds suspicious payments to it later.

## Testing

- One seam, as in every phase: the HTTP API with the existing test client, throwaway database and Redis,
  and the simulator behind it. Staff sign in the way people do, with codes made from the secret they were
  shown. Jobs are run directly with a chosen time. Results are read back through the API, the emails the app
  tried to send, and the ledger totals.
- A good test says what a person can or can't do, not how it is built.
- **Access**: every staff route with every role, a shop owner, someone signed out, and a staff member
  whose role was just taken away.
- **Signing in**: a used code, an old code, too many tries, a used backup code, setting up with only a
  password, 30 minutes with an open page, 12 hours, and a password reset.
- **Second person**: your own request, two approvals at once, a changed value, a removed colleague, and 7
  days.
- **Money**: approving twice at once, approving a payout days old, a refund during a check, an account that
  changed, refusing, a lost answer after approving. The ledger adds up to zero and no balance is
  below zero after each.
- **Pausing**: during a payout run, and during a payment.
- **Files**: a wrong kind with a right name, too large, a script inside, another role, and stored bytes that
  can't be read without the key.
- **Log**: a line for each action, none when the change isn't saved, and the database refusing changes.
- Migrations go up and down on a database with shops, staff, holidays and a waiting payout.
- Screens are tried at phone and desktop width, by keyboard, in light and dark mode, with loading, empty and
  error states. Signing in is tried with a real authenticator app.

## Not included

- Fraud: rules, held payments, blocking, the test model. Its own spec, after this.
- Card disputes (phase 7), automatic checks with the government's register, chat or tickets with shops.
- Signing in as a shop, refunds by staff, showing whole phone or account numbers.
- Locking one person's account, scanning files for viruses, downloading the log, other sign-in keys than an
  authenticator app, and authenticators for shop teams.
- General limits on requests. They have their own agreed plan.

## Notes

- Placeholders until the business and the licence rules settle them: the limits, GHS 20,000 and 100,000, the
  6 years and the 90 days.
- Decided while writing this, not asked before: approving a business needs one person; it also ends the 10%
  hold; owners are told about a new fee or limits; setting up an authenticator needs an emailed code; files are
  kept in the database; a difference in the money check doesn't stop payouts; the command for adding staff stops
  in production after two admins; and finance may let payouts continue that they stopped by refusing one, with a
  second person.
- Build order: signing in and the log first, as everything else relies on them.

## Changed on 30 December 2026

These two decisions replace what is written above.

- **The Shops page lists the shops** below the search, newest first and 25 at a time, for every role. It
  shows only the name, the code, when it joined, and whether it is paused or its papers wait, with a filter
  for the last two. It holds nothing private, so looking at it isn't in the log. Searching and opening a
  shop still are.
- **Admins need nobody's approval.** Letting a shop continue, a fee, higher limits, a new colleague, another
  role, and a payout above GHS 100,000 work at once for an admin, with a new code from the app. The first
  five are in the log as made without a colleague. Everyone else still asks a colleague. There must still be
  two admins who can sign in, and nobody changes, removes or resets themselves.
