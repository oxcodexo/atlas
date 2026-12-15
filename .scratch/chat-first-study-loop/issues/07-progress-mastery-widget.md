# 07: Progress mastery widget in ATLAS chat

**What to build:** The ATLAS Study session dashboard carries a pinned interactive mastery overview. It shows per-course mastery bars, weak concepts, a suggested next concept, and Practice buttons that ask ATLAS for a targeted quiz. It refreshes after each graded quiz and never presents session task progress as academic mastery.

**Blocked by:** 06 (prose and code quiz modes in ATLAS chat).

**Status:** ready-for-agent

- [ ] ATLAS pins a compact mastery overview to the Study session dashboard with a fixed widget template.
- [ ] The overview shows per-course mastery bars, weak concepts, a suggested next concept, and a last-updated timestamp.
- [ ] Practice buttons send a prompt to ATLAS to start a targeted quiz on the selected concept.
- [ ] The widget refreshes after each graded quiz in every supported mode without requiring a page reload or a separate progress page.
- [ ] The widget has a markdown fallback when inline widgets are unavailable or rendering fails.
- [ ] `progress_card` is used only for quiz-in-progress status, such as question 3 of 10; it is never used for mastery.
- [ ] On request, ATLAS drills into concept detail through the existing progress and mastery read tools, including confidence, prerequisites, and supporting attempts.
- [ ] No progress pages or read-only progress archive are added.
- [ ] No unsolicited push or daily cron notification is introduced.
- [ ] The mastery snapshot respects the sensitivity boundary and never includes personal or restricted material.
- [ ] Prompt and gateway smoke coverage verify widget rendering, the markdown fallback, Practice prompts, refresh after each quiz mode, card semantics, drill-down, and the absence of progress pages.
