# App Store: privacy answers and review checklist

`ios/Runner/PrivacyInfo.xcprivacy` states what the iPhone app collects. The "App Privacy" answers in App Store Connect
and the Privacy policy must say the same. Change all three together. "Collect" is Apple's word for data that leaves
the phone and is kept.

Everything below is linked to the member's account, and none of it is used for tracking. There is no advertising or
analytics library in the app.

| Apple's category | What it is here | Purpose |
|---|---|---|
| Name | Display name | App functionality |
| Email address | The account's address, used to sign in and for e-mail the member chose | App functionality |
| User ID | The Agora account id | App functionality |
| Device ID | The push token, and the devices signed in to the account | App functionality |
| Emails or text messages | Chat messages | App functionality |
| Photos or videos | Profile photo, pictures in posts and chats | App functionality |
| Other user content | Profile, posts, questions, answers, files | App functionality, product personalisation (matching) |
| Customer support | Support tickets and reports | App functionality |
| Product interaction | "More like this", saved and skipped suggestions, follows | App functionality, product personalisation |

Not collected: location, contacts, health, browsing history, purchases (none are sold in the app), advertising data.
The date of birth is asked once to check the age, and only the result is kept.

"Required reason" API: file timestamps of files inside the app's own container (`C617.1`). Plugins bring their own
manifests for what they use (for example settings storage).

A person has to confirm this table against the servers as they really run before the first submission.

## Where a reviewer finds what Apple asks for

| Guideline | In the app |
|---|---|
| 1.2 report content | Chat: hold a message > Report message. Posts, answers and profiles: the menu |
| 1.2 block a person | Chat: hold a message > Block, or the person's profile. Everywhere else: the profile or the menu. Settings > Safety lists and undoes blocks |
| 1.2 rules and a contact | Settings > Community rules and safety contact; Settings > Help and support |
| 5.1.1(v) delete the account | Settings > Delete my account. It is switched off at once and deleted after 30 days; signing in before that offers to keep it |
| 1.2 filter | Settings > Safety > Muted words; the server checks posts and messages |
| 5.1.1 privacy policy | Settings > Help and support (when the build has `AGORA_WEB_URL`) |

## Needs a person

- An Apple Developer membership, the final bundle id, and the push key (`lib/agora/push/README.md`).
- The age rating questions, the store texts and screenshots, and a sign-in for the reviewer.
- The encryption question. `Info.plist` says `ITSAppUsesNonExemptEncryption = false`; the app encrypts
  content itself with published, standard algorithms (secure messages, the Vault, encrypted chat notifications), besides
  HTTPS and the phone's own keychain. Check that answer before the first upload: with `false` in the file App Store
  Connect does not ask.
