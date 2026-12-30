# Setting up notifications

Optional. The app works without it.

People can get a message on their phone or computer when a payment, payout or refund needs their
attention, and customers can follow their own payment from its receipt. It goes through Google's
Firebase, which is free for this. Without the settings below the buttons stay hidden and everything
else works the same, also the list behind the bell.

Do this once, at https://console.firebase.google.com:

1. Create a project. It doesn't need Google Analytics.
2. In the project's settings, on the **General** tab, add a **Web** app. You don't need Firebase
   Hosting. It shows a `firebaseConfig` block. Don't paste the block itself: Docker can't read it.
   Copy these values to `.envs/.env.local`, each on its own line like `FIREBASE_PROJECT_ID=my-project`,
   without a comma:

   | Firebase | `.envs/.env.local` |
   |---|---|
   | `projectId` | `FIREBASE_PROJECT_ID` |
   | `apiKey` | `FIREBASE_API_KEY` |
   | `appId` | `FIREBASE_APP_ID` |
   | `messagingSenderId` | `FIREBASE_SENDER_ID` |

3. On the **Cloud Messaging** tab, under **Web Push certificates**, choose **Generate key pair**. Copy
   the long value to `FIREBASE_VAPID_KEY`.
4. On the **Service accounts** tab, choose **Generate new private key**. It downloads a file. Copy its
   `client_email` to `FIREBASE_CLIENT_EMAIL`. Copy its `private_key` to `FIREBASE_PRIVATE_KEY`, with the
   double quotes, on one line, and with every `\n` in it. Then delete the file.
5. Run `make build`, sign in at http://localhost:3000, press the bell, then **See all** and
   **Settings**, and turn notifications on.

The private key lets anyone send messages as you. Keep it only in `.envs/.env.local`: not in git, an
email or a chat. If it gets out, delete it in the Google Cloud console, under the service account's
keys, and make a new one. The other values are public.

Browsers only allow notifications on a secure address, so they work on this computer and online, but
not through `make phone`. On an iPhone the site has to be added to the Home Screen first. The page
explains how.
