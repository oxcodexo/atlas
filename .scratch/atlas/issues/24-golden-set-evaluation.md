# 24: Golden set evaluation harness

**What to build:** A repeatable evaluation of ADA quality using twenty reference questions with answers and citations. After a model or prompt change, the student can run the set and compare answer accuracy, citation validity, tool use, and latency instead of guessing whether the change helped.

**Blocked by:** 16 (OpenClaw and ADA tutor cited answer), 19 (Quiz runner and deterministic grading), 21 (Quiz/progress MCP and exam-critical review).

**Status:** ready-for-agent

- [ ] The golden set contains twenty ADA questions with reference answers, citations, difficulty, and concept IDs.
- [ ] The runner sends each question through the tutor/agent path or the equivalent API and records the answer, citations, tools used, and latency.
- [ ] The report shows answer accuracy, citation validity, tool use, failures, and per-question detail.
- [ ] Results are saved per run with model, prompt, and version metadata so runs can be compared.
- [ ] The harness is documented as a manual or on-demand evaluation, not a pass/fail CI test.
- [ ] The student can review and revise reference answers and labels.
