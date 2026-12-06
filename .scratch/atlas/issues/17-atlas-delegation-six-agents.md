# 17: ATLAS delegation and six-agent topology

**What to build:** ATLAS receives a question, identifies the course, and delegates to the right tutor. All six tutors exist with separate workspaces, prompts, models, and tool policies; each can read across courses but write only its own, while ATLAS writes only syntheses.

**Blocked by:** 16 (OpenClaw and ADA tutor cited answer).

**Status:** ready-for-agent

- [ ] ATLAS and the six tutors are configured with separate workspaces, system prompts, model assignments, tool policies, and sessions.
- [ ] Each tutor is paired with its confirmed course title, and the pairing is visible in the agent configuration and audit.
- [ ] ATLAS identifies the course and delegates with course, question, mode, context, and the resolved request language; the correct tutor answers.
- [ ] ATLAS and every tutor mirror the latest user message language per reply and fall back to the account UI language through `user_profile` when the request is ambiguous.
- [ ] Explain, solve, quiz, and review modes reach the appropriate tutor behavior.
- [ ] Tutors can read all courses but write only their own; ATLAS writes only cross-course syntheses.
- [ ] No agent has shell, config, or host-access tools.
- [ ] A smoke test routes one question per course and the audit shows the delegation chain and tools used.
