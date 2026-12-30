# 10: Add and remove staff

**What to build:** Admins manage colleagues in the console instead of with a command.

**Blocked by:** 04 Pause a shop, and let it continue with a second person.

**Status:** ready-for-agent

- [ ] An admin asks to add someone or change a role, and another admin approves with a new code
- [ ] A new colleague gets an email to choose a password, then sets up an authenticator. Someone in a
  shop's team needs a separate account
- [ ] An admin removes someone alone, with a new code. They are signed out at once, and their open
  requests and first approvals end
- [ ] The last two admins can't be removed or given another role, also when two admins try it at once
- [ ] The existing command stops in production once there are two admins. Elsewhere it keeps working
- [ ] A changed role counts from the next request, and is in the log with the rest
