# Our own staff

The people who work for NextGen Pay, not for a shop, have their own pages at `/staff`. Anyone else
who opens that address sees that the page doesn't exist.

## Before the first one

Staff can't sign in without `ENCRYPTION_KEY`, and businesses can't send their papers. It keeps the
secrets of authenticator apps, and those papers, unreadable in the database.

1. Make a random value:

   ```bash
   python3 -c "import secrets; print(secrets.token_urlsafe(32))"
   ```

2. Add it to `.envs/.env.local` as a new line, `ENCRYPTION_KEY=` and the value.
3. Run `make build`.

Keep a copy somewhere safe, never in the code. With another key, nobody's authenticator works any
more and everyone has to set it up again. The papers of businesses can't be read any more either.

## Adding someone

The first two admins are added with a command on the server:

```bash
make staff args="ama@example.com admin Ama Mensah"
```

The role is `support`, `compliance`, `finance` or `admin`. They need an email address that isn't in
a shop's team. On your own computer the email arrives at http://localhost:8025.

Once there are two admins, the command refuses in production. An admin then opens **Our staff**, presses
**Add staff member**, gives a reason and enters a new code. The new colleague gets an email to choose a
password at once. Its link works for 48 hours.
Elsewhere, such as on your own computer, the command keeps working.

## Another role, or leaving

Both are under **Our staff**. Each takes one admin and a new code, and works at once:

- **Change role** counts from the colleague's next click. What they asked for and may no longer do ends.
- **Remove** signs the colleague out everywhere. Their open requests and their first approvals of large payouts end. What they did
  stays in the log. Someone who comes back starts as new.

There must always be two admins who can sign in, so the last two can't be removed or get another role. An
admin who never set up their authenticator doesn't count. Nobody can do this to themselves.

## Signing in

The first time:

1. Open the link in the email and choose a password.
2. Sign in with it, and enter the code that is emailed.
3. Scan the QR code with an authenticator app, such as Google Authenticator, and enter the code it
   shows.
4. Save the 10 backup codes. Each signs you in once if you lose your phone.

After that you sign in with your password and a code from the app. A new password never replaces
the app. After 5 wrong codes there is a wait of 15 minutes, or 2 on your own computer.

You are signed out after 30 minutes without using the pages, with a warning 2 minutes before, and
after 12 hours in any case. The server decides this. Clicking, typing and scrolling count as use,
what the page asks by itself doesn't.

## A lost phone

With a backup code you can still sign in. Without one, an admin opens **Our staff**, presses
**Lost phone** and enters a new code from their own app. Speak to the colleague first, so you know
it is really them. They are signed out everywhere, get an email, and set up the app again when they
next sign in. Nobody can reset their own.

If no admin can sign in any more, use the command on the server:

```bash
make reset-authenticator args="ama@example.com"
```

## Helping a shop

Everyone who works here sees the shops under **Shops**, newest first: only their name, code, when they
joined, and a status: **Active**, **Payouts paused**, or **Paused** when new payments are paused too,
with **Papers waiting** next to it when a business waits for a check. The filters **Paused** and
**Papers waiting** show only those. The search above the list finds a shop by its name, its code, the
owner's email or a payment's reference. A shop's page shows the team, balance, fee, limits, payments,
payouts, refunds and what colleagues did before.

- Phone and account numbers are partly hidden, also in what the server sends.
- Nobody here can take a payment, make a refund or sign in for a shop.
- **Notes** are for colleagues, and the shop never sees them. They can't be changed or removed, so leave
  out phone numbers, account numbers and codes.
- Every search and every opened shop is saved in the log first. Looking at the list isn't. An email, phone or account number that
  was searched for is partly hidden there.

## Pausing a shop

Compliance and admins can pause a shop on its page, at once and alone. They choose:

- **Only payouts**, or **payouts and new payments**. What was already started goes on. The money stays in
  the shop's balance, and the owner can still sign in and make refunds.
- **Whether it is about fraud.** If not, the owner reads the reason in an email and on Home. If it is,
  nobody in the shop sees the reason. They only hear that the shop is paused, and where to write.

With new payments paused, customers read on the shop's link that it can't take payments right now.

## Checking a business

An owner sends the registration number, TIN and certificate under **Business papers**, which Home links
to. The certificate is a JPG, PNG or PDF of up to 5 MB. One set is checked at a time.

- It is under **To do** for compliance and admins, who read the numbers and open the certificate on the
  shop's page. Support and finance only see how far the check is, and why papers were refused.
- **Approving** takes a new code from the app, and one person is enough. The shop becomes a registered
  business that can take GHS 10,000 at once and GHS 100,000 a day, or more if it already could. New
  payments are no longer partly held. What was held before goes out on its own day.
- **Refusing** takes a reason. The owner reads it in an email, on Home and under **Business papers**, and
  can send everything again.
- A decision can't be changed. The certificate of refused papers is deleted after 90 days
  (`KEEP_REFUSED_FILES_DAYS`). The numbers, the decision and its reason stay.
- Opening the certificate is saved in the log first. The browser is told not to keep it and to run
  nothing in it. Files aren't checked for viruses, so don't download them.
- The numbers and the file are stored encrypted in our own database, and never in the log.

## Checking large payouts

Payouts of more than GHS 20,000 wait under **To do** for finance and admins. They see how the amount is
made up, what the shop is usually paid, and since when its account is in use.

- **Approving** takes a new code from the app, and sends the money at once to the account in use. It
  can't be taken back. Above GHS 100,000 two people have to approve, or one admin.
- When the shop's account changes, or someone who approved loses the role, it has to be approved again.
  It can't be approved without an account that works, or while the shop's payouts are paused.
- **Refusing** takes a reason. The money goes back to the shop's balance and its payouts are paused. The
  owner reads the reason, unless it is about fraud.

## Changing a shop's fee and limits

Under **Fee and limits** on a shop's page:

- **The fee**, from 0% to 5%: finance asks for another one and a colleague approves it. It
  counts for payments that start afterwards. Earlier payments keep their fee.
- **The limits** for one payment and for a day: compliance and admins change them. Lower ones work at
  once. When either one goes up, a colleague has to approve it.
- **An admin** needs no colleague for either, only a new code.
- The owner gets an email with the old and new values, without the reason.

## Holidays

Finance and admins keep the days without payouts under **Money**, then **Holidays**. One person is enough.

- Only days from tomorrow on can be added, renamed or removed, so a payout morning never changes while it
  runs. Shops see their new payout day at once.
- A year is **expected** until someone has compared it with the government's list and confirms it. From
  November the next year is under **To do** until then. A confirmed year can still change.

## The money check

Under **Money** finance and admins also see what the daily check found for each provider. Under **To do**
they find:

- **A difference**, until a later daily check adds up.
- **Money under way for more than a day**, until we know how it ended.

Neither stops payouts, and nothing is corrected by itself. See [the daily money
check](running.md#the-daily-money-check).

## What needs a colleague

Letting a shop continue, another fee and higher limits take two people. One asks, with a reason. Another
one who may do it too finds it under **To do**, and approves it with a new code from their app or refuses
it with a reason.

**Admins need nobody.** What they change works at once, with a reason and a new code from their app. It is
in the log as "Changed without a colleague", and it ends what a colleague asked for about the same thing.
So one admin alone can change fees, limits and roles and send any payout: give this role to few people.

- Nobody can answer their own request, but they can take it back.
- A request ends after 7 days, when the person who asked loses the role, or when what it would
  change has changed since.
- Asking, approving, refusing and taking back are in the log, with the reason. Emails, phone and account
  numbers in a reason are partly hidden there.

After a refused payout, finance may also ask for and approve that the shop continues.

## Hearing that something waits

- **The bell** on every page counts what is new on this person's To do list. Opening it, or To do, clears
  the number on all their devices. What a colleague finished is gone from it, and support has no bell,
  because nothing ever waits for them.
- **A message** on the page says it when something arrives. While a window is open it waits until that is
  closed.
- **An email** on working days at 8:00 (`STAFF_EMAIL_HOUR`), with only how many things wait. It comes once
  a day, also when the servers start later, and not when nothing waits.

The bell looks every 15 seconds. That doesn't count as using the page, so it never keeps someone signed in.

## Showing it to someone

`make practice` fills one shop, **Practice shop (simulated)**, with something to show: six weeks of
sales with refunds and payouts, a payout above GHS 20,000 that waits for a check, and a business to
approve. Nothing in it is real, the certificate says so itself, and no other shop changes.

1. Follow [Before the first one](#before-the-first-one), if you haven't yet. The command needs
   `ENCRYPTION_KEY` too.
2. Make two colleagues, one to ask for something and one to approve it:

   ```bash
   make staff args="efua@example.com admin Efua Owusu"
   make staff args="kojo@example.com finance Kojo Asante"
   ```

3. Open both emails at http://localhost:8025 and [sign in](#signing-in) as each of them. Use two
   browsers, or a private window for the second one, so both stay signed in.
4. Fill the shop:

   ```bash
   make practice
   ```

5. As Efua, open **To do**. Look at the large payout and approve it, then open the business and its
   certificate and approve that too. Each takes a new code from the app, so wait for the next one.
6. To show a second person: as Kojo, open the shop and ask for another fee. Finance can't approve
   its own request. As Efua, press the bell and approve it.
7. As Efua, open **Activity** to show that all of it was saved.

Run `make practice` again before the next demo. It fills the days since, and brings back a payout and a
business to check when they were decided. Its limits are reset, and a pause ends. A fee you changed
stays.

To see the shop as its owner, press **Forgot your password?** on the sign-in page and enter
`practice-shop@example.com`. The email arrives at http://localhost:8025 too.

The command refuses to run in production.

## Who did what

Admins read the log under **Activity**, by person, by what happened, by shop and by date. The database
refuses to change or delete a line. What was done with a command shows as "Command on the server".
