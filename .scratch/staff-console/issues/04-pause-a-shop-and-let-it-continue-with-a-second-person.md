# 04: Pause a shop, and let it continue with a second person

**What to build:** Compliance or an admin stops a shop at once. Letting it continue takes a
colleague's approval. This also starts the To do list and the requests that later tickets use.

**Blocked by:** 02 Sign out by itself, lost phones and the activity log; 03 Find and open a shop.

**Status:** done

- [x] A shop is paused at one of two levels, payouts only or payouts and new payments, with a reason
  and whether it is about fraud
- [x] The form says whether the owner will read the reason. About fraud, neither the owner nor the
  shop's team can see it anywhere
- [x] The change locks the shop, so it can't cross with a payout run or a payment that is starting.
  What was already started goes on
- [x] With payouts paused, money stays in the balance and is paid with the next payout once the shop
  continues
- [x] With payments paused, customers read it on the shop's link and on requests for an exact amount
  before entering anything, and cashiers when they try
- [x] The owner gets an email and a notification, and Home shows the pause and the support address.
  The owner can still make refunds
- [x] Asking to continue makes a request. Someone else with the right role approves it with a new
  code, or refuses it with a reason
- [x] Nobody approves their own request. It can be taken back, and ends after 7 days or when the
  person who asked loses the role. If the old value has changed it can't be approved
- [x] Two approvals at once make the change once
- [x] The first staff page is To do: what this person may handle, oldest first, and what they asked
  for themselves
- [x] Pausing, asking, approving, refusing and taking back are in the log
