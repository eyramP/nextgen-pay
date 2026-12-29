# 02: Get paid at 7:00 am

**What to build:** Every working day at 7:00 am each shop is paid what it earned before midnight. The Payouts page shows the next payout with its day, and past payouts with the payments they cover.

**Blocked by:** 01 (Add a payout account)

**Status:** ready-for-agent

- [ ] Pays Monday to Friday except listed holidays; after a weekend or holiday everything waiting goes out together
- [ ] A payment just before midnight is included and one just after is not; if the system was down at 7:00, payouts go as soon as it is back that day
- [ ] At most one payout per shop for each payday, also when the job runs twice or many times at once
- [ ] Less than GHS 10 waits, and a shop without an account waits; both are paid later in full, and the page says why
- [ ] The money leaves the balance when the payout starts and is on its way out in the ledger until the provider confirms it; no balance goes below zero
- [ ] The payout is saved before the provider is asked; a lost answer is checked again with the same reference and never sent twice
- [ ] Each payout saves how its amount was made up: sales, fees and anything left over; the parts add up to the amount
- [ ] Holidays are stored in the database with Ghana's 2027 list and changed with a command; a missing next year is reported in good time
- [ ] `make payday` sends the next payouts at once, including today's money, and refuses to run in production; nothing is paid out in production
- [ ] Test accounts succeed, fail or give no clear answer
- [ ] Payouts are labelled as simulated; `make ledger` shows money on its way out and balances
- [ ] Migrations go up and down on a database with payments
