---
name: tailor
description: Write the tailored CVs waiting in the JobDash queue.
disable-model-invocation: true
context: fork
agent: job-tailor
allowed-tools: mcp__jobdash__next_jobs, mcp__jobdash__submit_cv
---

Write every CV waiting in the JobDash queue, following your instructions.
