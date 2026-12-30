# 01: The bell, with payments

**What to build:** A team member sees a bell on every dashboard page with the number of new payments. Opening it shows the latest 10 and clears the number, and pressing one opens Payments.

**Blocked by:** None (can start immediately)

**Status:** done

- [x] The bell is next to Sign out on every dashboard page, on a phone too, and developers don't have it
- [x] The number stops at "99+" and is updated within about 10 seconds while the page is open and visible
- [x] A payment and its notification are saved together or not at all, and only once however often the provider repeats it
- [x] It works without Firebase and when the queue for background work is broken; sending to devices works as before
- [x] Opening the list clears the number on all of the person's devices, but not for colleagues
- [x] One that arrives while the list opens still counts as new, and an old page never brings the number back
- [x] New ones are highlighted while the list is open
- [x] People see only what their role allows now, from when they joined, and nothing of a shop they left
- [x] With more than one shop, each line has the shop's name
- [x] No names, phone numbers, cards or accounts in any reply; simulated ones say so
- [x] Records older than 90 days are removed every hour, and the 90 days are a setting
- [x] Loading, empty and error states with "Try again"; works at phone width, by keyboard, and in light and dark mode
