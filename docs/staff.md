# Our own staff

The people who work for NextGen Pay, not for a shop, have their own pages at `/staff`. Anyone else
who opens that address sees that the page doesn't exist.

## Before the first one

Staff can't sign in without `ENCRYPTION_KEY`. It keeps the secrets of their authenticator apps
unreadable in the database.

1. Make a random value:

   ```bash
   python3 -c "import secrets; print(secrets.token_urlsafe(32))"
   ```

2. Add it to `.envs/.env.local` as a new line, `ENCRYPTION_KEY=` and the value.
3. Run `make build`.

Keep a copy somewhere safe, never in the code. With another key, nobody's authenticator works any
more and everyone has to set it up again.

## Adding someone

```bash
make staff args="ama@example.com support Ama Mensah"
```

The role is `support`, `compliance`, `finance` or `admin`. They need an email address that isn't in
a shop's team. On your own computer the email arrives at http://localhost:8025.

## Signing in

The first time:

1. Open the link in the email and choose a password.
2. Sign in with it, and enter the code that is emailed.
3. Scan the QR code with an authenticator app, such as Google Authenticator, and enter the code it
   shows.
4. Save the 10 backup codes. Each signs you in once if you lose your phone.

After that you sign in with your password and a code from the app. A new password never replaces
the app. After 5 wrong codes there is a wait of 15 minutes, or 2 on your own computer.
