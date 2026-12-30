# 02: Sign out by itself, lost phones and the activity log

**What to build:** An unused console signs itself out. An admin helps a colleague who lost their
phone, and looks up who did what.

**Blocked by:** 01 Sign in with an authenticator app.

**Status:** done

- [x] After 30 minutes without use the server ends the session. The page's own regular requests don't
  count as use
- [x] The page warns 2 minutes before and offers to stay signed in
- [x] 12 hours after signing in, the session ends however busy it was
- [x] An admin sees the list of staff with their role and whether an authenticator is set up
- [x] An admin resets a colleague's authenticator, not their own, with a new code from their own app.
  The code counts for that one action. The colleague is signed out everywhere, gets an email and sets
  it up again
- [x] A command on the server does the same when no admin can sign in, and is logged as made on the
  server
- [x] An admin reads the log, newest first and 25 at a time, and filters by person, kind and date.
  Filtering by shop moved to 03
- [x] Other roles are told that their role doesn't allow it
