# 05: Check large payouts

**What to build:** Finance or an admin checks a waiting payout, and approves or refuses it. Very large
ones need two people.

**Blocked by:** 04 Pause a shop, and let it continue with a second person.

**Status:** ready-for-agent

- [ ] Waiting payouts are on To do for finance and admins, with the amount, how it is made up, the
  shop's usual payouts, and when its account last changed
- [ ] Approving takes a new code and sends it at once, to the account in use, shown partly hidden
- [ ] Above GHS 100,000, a setting, two different people approve before it is sent
- [ ] If the account changed after the page was opened or after a first approval, approving starts
  again. Without a working account, or while payouts are paused, it can't be approved
- [ ] A payout that waited for days isn't seen as lost: when the provider was asked is saved
  separately
- [ ] Refusing takes a reason, puts the money back through the ledger and pauses payouts, in one
  commit. Finance may ask for and approve that these payouts continue
- [ ] The owner hears that it was sent or refused
- [ ] Two approvals, or an approval and a refusal, at once have one result. The money moves once, the
  ledger adds up to zero, and a lost answer after approving is handled as for other payouts
- [ ] The guide for trying payouts says how to check one
