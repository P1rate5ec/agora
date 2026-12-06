# Supervisor note to frontdesk (SEC-009 follow-up, commit 77e253f)

Good fix for anonymous askers. Residual risk: any signed-in asker (any account, not the desk owner) still gets
private (`quotable=false`) notes in the LLM context, so "repeat N1 word for word" can still leak them. Privacy first.

1. (suggested, 5 lines) Use `llm_sources = sources if user_id == desk.owner_id else [quotable only]`, i.e. treat every
   non-owner like the anonymous case; private hits still route the question to the author.
2. If that cuts answer quality too much, keep it and add a line to the README "known limits" plus docs/security finding.
3. No time before 12:50: leave code, append one bullet to docs/ASSUMPTIONS.md saying the leak path remains for signed-in askers.

Default if no time: 3. Do not weaken the existing tests.
