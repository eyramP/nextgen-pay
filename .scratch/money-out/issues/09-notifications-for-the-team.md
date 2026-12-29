# 09: Notifications for the shop's team

**What to build:** People on a shop's team turn on push notifications with a button and choose what they hear about. The user creates the Firebase project for this ticket.

**Blocked by:** 05 (Change the payout account safely), 07 (Refunds in the shop's figures)

**Status:** ready-for-agent

- [ ] The browser asks only after the button is pressed; refusing, or a browser that can't do it, changes nothing else
- [ ] iPhone users see how to add the site to their Home Screen first
- [ ] Each kind goes only to the roles in the spec, checked when it is sent; each person can switch each kind off, except "payout account changed"
- [ ] Texts have no names, phone numbers, card digits or account numbers, and simulated ones say so
- [ ] Pressing one opens the right page, after signing in if needed
- [ ] Signing out, or Firebase saying a device is gone, forgets the device
- [ ] Sent in the background after the money is saved; a failure never affects the money, and emails still go
- [ ] Without Firebase keys the buttons are hidden and everything else works; tests never contact Google
- [ ] The user has written steps for Firebase, and the private key goes only in the private settings file
- [ ] Tried in a real browser on this computer
