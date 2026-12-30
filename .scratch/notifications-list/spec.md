# Notifications in the app

Between phases 5 and 6 of NextGen Pay. Agreed 2026-12-30. **Status:** tickets approved 2026-12-30.

## Problem

An owner turned notifications on and took a payment. Google accepted the message, but the owner saw
nothing. A phone, computer or browser can hide a notification without telling us, and once it is
missed there is nowhere in the app to look it up.

## Solution

A bell on every dashboard page shows how many notifications are new. Pressing it opens the latest ones,
and pressing one opens what it is about. A new one also shows for a moment on the page itself. All of
this works without Firebase, whatever the phone, computer or browser hides.

## User stories

**The bell**
1. As a team member, I see a bell at the top of every dashboard page, on a phone too, so I never have to
   look for it.
2. I see how many notifications are new, up to "99+", so I know whether to look.
3. I open the list and the number goes away, so I don't have to press each one.
4. I open it on my phone and the number also goes away on my computer.
5. What a colleague has opened doesn't change my number.
6. One that arrives just as I open the list still counts as new.

**The list**
7. I see the latest 10, each with what happened and when, like "GHS 50.00 received".
8. The ones that are new since last time are highlighted while the list is open.
9. Problems I haven't seen yet come first: a failed payout, a payout waiting for a check, a failed refund
   and a changed payout account. So ten payments never hide one.
10. As someone in more than one shop, I see all of them in one list, with the shop's name on each line.
11. As someone in one shop, I don't see its name repeated.
12. When there is nothing yet, I read what will appear here.
13. When the list can't load, I am told so and can try again.
14. I open "See all" for everything from the last 90 days, 25 at a time.

**Pressing one**
15. I press a payment and see that exact payment at the top of Payments with its details open, even if it
    is weeks old.
16. As an owner or admin, I press a failed refund and land on its payment, so I can try again at once.
17. I press one about a payout or the payout account and land on Payouts.
18. A notification on my phone or computer takes me to the same place, signing in first if needed.
19. If I can no longer see that payment, I am told so and see the usual list.

**On the page**
20. When something happens while I am on any dashboard page, a small message shows for about 6 seconds.
21. When more arrive meanwhile, it says "3 new notifications", and pressing it opens the list.
22. A problem stays until I close it.
23. I can close any message, and it never covers what I am typing or takes the keyboard away from it.
24. When I open a page, older ones don't show as messages. Only the bell counts them.
25. As a screen reader user, I hear a new message without losing my place.
26. If I turned the sound on, a payment plays it on every dashboard page, not only on Home.

**Who sees what**
27. I see only what my role allows now. If my role changes, so does my list.
28. As a new team member, I see only what happened after I joined.
29. When I leave a shop, its notifications are gone from my list.
30. As a developer, I have no bell, because nothing is meant for that role yet.

**Settings**
31. I reach the settings from the Notifications page.
32. I switch a kind off and it no longer pops up on my phone or computer, but it still appears in the
    list.
33. I switch the payment sound on or off there, next to my other choices.
34. Without Firebase I still have the bell, the list and the sound. Only the part about this device is
    missing.

## Decisions

**Structure**
- The notifications module owns this too. It gets one record per event in a shop, not one per person,
  and one moment per person: up to where they have seen the list.
- A record holds the shop, what happened, what it is about, the amount, whether it was simulated, and
  when. No names, phone numbers, cards or account numbers. Its text is made when it is read, from the
  same texts as the ones sent to devices.
- Customers' events are not recorded.

**Recording**
- An event is saved in the same commit as the change that caused it. If the payment is saved, so is its
  notification, and if not, neither is. Sending to devices stays as it is: afterwards, in the
  background, and allowed to fail.
- The same event about the same thing is recorded once, enforced by the database, however often a
  provider repeats itself.
- It is recorded whether or not Firebase is set up, and whatever kinds people switched off.

**Reading**
- The list belongs to the signed-in person, across their shops, so it has no shop in its address. Every
  read checks the team and role again, and starts from when they joined each shop.
- Who hears about each kind stays as it is for devices:

| Kind | Who |
|---|---|
| Payment received | Owner, admins, cashiers |
| Payout sent | Owner, admins |
| Payout failed or waiting for a check | Owner |
| Payout account changed | Owner |
| Refund failed | Owner, admins |

- Opening the list saves how far the person has seen, up to the newest one shown. It never moves back.
- One request gives the number and the latest ones. The page asks every 10 seconds while it is open and
  visible, once for the whole dashboard.
- Newest first. In the bell, unseen problems go before the rest. In the full list everything is in order
  of time.
- Records older than 90 days are removed every hour.

**Screens**
- The bell sits next to Sign out. On a phone it opens across the width of the screen.
- The Notifications page becomes the full list. The settings move to their own page, linked from it.
- Home loses its Notifications button and its sound switch. Home still updates and highlights new
  payments, and doesn't announce or play them a second time.
- Developers lose the sound switch they have on Home now, as they have no notification settings.
- Payments can be opened at one payment, which is loaded on its own when it isn't in the list. The
  address holds only the payment's id. It works only for someone who may see that shop's payments.
- The banner about simulated payments stays on every page, and simulated ones say so in the list.

## Testing

- One seam, the same as before: the HTTP API with the existing test client, throwaway database and
  Redis. Payments, refunds and payouts are made the way people make them, and the list is read back
  through the API. The hourly clean-up is run directly with a chosen time.
- The stand-in that collects what goes to devices stays, to show that sending still works.
- **Recording**: every kind; repeated answers; many at once; without Firebase; with the queue for
  background work broken; nothing recorded when the change itself is not saved.
- **Seen**: two people, two devices, one arriving while the list is opened, and an old page that reports
  late.
- **Access**: every role, a changed role, someone who joined later, someone who left, and another shop.
- **Paging** while new ones arrive, and the edge of the 90 days.
- **Private details**: no phone number, card, account or name in any reply.
- The migration goes up and down on a database with payments.
- The screens are tried in a browser at phone and desktop width, by keyboard, in light and dark mode:
  one message, several at once, a problem, a lost connection, and an older payment opened from the list.

## Not included

- New kinds of notifications, deleting, searching or filtering them, a list for customers, and emails
  about them.
- Notifications from before the release. The list starts empty.
- An instant connection. New ones appear within about 10 seconds.
- Finding out why a computer or phone hid a notification.

## Notes

- 90 days, 10 seconds and 6 seconds can be changed later. The 90 days are a setting.
- Fraud alerts and staff messages of phase 6 can use the same list.
