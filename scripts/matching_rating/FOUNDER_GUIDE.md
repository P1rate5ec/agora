# Rating test: your guide

**What it answers:** are the people Agora suggests worth a conversation, and is today's way of choosing better than
simpler ones? Each researcher gives about 30 minutes, on their own, with no account and no app.

## Before you start
1. **Invite 15 to 20 researchers.** Adults only. Under 12 returned files means no verdict at all, so invite a few
   spare. Mix fields, and include some with few or no papers.
2. **Get a clear yes from each** to use their profile, and ask separately whether other testers may see it.
3. **Have the profiles file made.** It holds each tester and the people who could be suggested to them: public
   information only, or information given with permission. Aim for 50 or more possible people in each tester's area.
   There is no automatic collector: ask an engineer to prepare it (format in `README.md`).
4. **Choose a deletion date** (two or three months ahead) and a contact address for questions.
5. **Ask someone who knows privacy law to read `CONSENT.md`.** It is a draft, not legal advice.

## Run it
1. The engineer runs `build`. You get one page per tester, a send list (code, name, file) and a private answer key.
2. Read the warnings it prints. Fix the profiles and build again **before** sending anything.
3. Send each person **only their own file**. Never send anything whose name starts with `PRIVATE`.
4. Collect the `rating-R__.json` files they send back into the `results` folder, then run `analyze`.

A message you can send:

> Could you spare 30 minutes to help test how Agora suggests research contacts? Open the attached file in a web
> browser (a computer works best), say whether you would want to talk to each person about your work, then press
> "Save results file" and send that file back to me. It works offline. Please do not forward it. Could you return it
> within two weeks?

## Read the report
Look at "Verdicts" first. The rule behind it was written before any answer (`PREREGISTRATION.md`); do not change it
after seeing results.
- **Current defaults beat random:** the suggestions mean something. If they do not, do not claim that matching works.
- **Current defaults beat word matching:** keep them. **Word matching wins:** have the co-author signal looked at.
- **No clear difference** does not mean "the same": this many people can only show large gaps.
- **No decision:** too few files, or answers that changed when a person was shown twice.
- **Bar:** the aim is that 60% of suggestions are worth a conversation.

## Afterwards
By the deletion date, delete the whole kit folder, the profiles file and the testers' messages. You may keep
`report.md` and `result.json`, which hold totals without names. If someone asks to be removed, delete their results
file and run `analyze` again. Keep all of it out of the code repository.
