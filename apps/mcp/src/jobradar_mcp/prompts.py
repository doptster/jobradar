"""Shortcuts: MCP prompts, shown in Claude's + menu under JobRadar."""

from __future__ import annotations

from .core import (
    mcp,
)

# -- shortcuts (MCP prompts: they show in Claude's prompt menu) ------------------------------

_FIND = (
    "First find the job: if '{job}' is a JobRadar fingerprint use it; otherwise look it up with "
    "search_jobs and tracker, and if more than one job matches, ask me which."
)


@mcp.prompt(title="Prep me for an interview")
def prep_for_interview(job: str) -> str:
    """A tailored interview briefing for one job: what they want, likely questions, your
    stories and gaps, questions to ask."""
    return f"""Help me prepare for my interview for: {job}

{_FIND.format(job=job)}
Then call interview_prep. If it says the description is missing, ask me to paste the job
description before going on. If you can search the web and the job isn't posted by a recruiter
for an unnamed client, look up the company: what it does, recent news (last 12 months), and
its tech stack or engineering blog. Cite links, and say so if you find nothing reliable.

Then give me the briefing as ONE artifact: a single self-contained HTML page (no external
data, no forms) with a header (job title, company, location and work mode, fit score, years
asked vs mine, skills covered, pay with "estimated" when it is) and one tab per prep area.
Tabs switch with clicks and arrow keys; the open tab is in the URL hash. The tabs:
1. Overview: the finding in one sentence, then a match board: each thing the role wants, a
   short quote from the job description, and a bar for how clearly my resume proves it
   (strong / partly shown / needs a number). Say the bars are your judgment.
2. What they want: the 3-6 things that matter most, each with the quote and my evidence.
3. Interview rounds: the loop at this level, the round mix from prep_brief, and what to
   prepare for each focus area.
4. Likely questions: 6-8, each with which of my experiences to use and what to cover.
5. Your gaps: each gap, why it matters here, and an honest way to handle it.
6. Company: news with links (or "nothing reliable found"), and what JobRadar knows.
7. Questions to ask: 3-5 sharp ones.
8. Practice: a checklist (ticks kept in the browser) from prep_brief's practice and focus
   items, the mock-interview questions if there are any, a day-by-day plan if there's an
   interview date, and how to start the "Mock interview" shortcut.
Keep it calm and readable in light and dark mode and on a phone. After the artifact, give me
a 3-line summary in chat.

Use only facts from my resume; never invent experience. Where a strong answer needs a detail
my resume doesn't show, write [add: what kind of detail]. End by offering a mock interview."""


@mcp.prompt(title="Mock interview")
def mock_interview(job: str) -> str:
    """A 5-question mock interview for one job, graded answer by answer and saved in
    JobRadar."""
    return f"""Run a mock interview with me for: {job}

{_FIND.format(job=job)}
Then call start_mock_interview (if the job isn't in my tracker, ask me before saving it).
If the job has no description in JobRadar (get_job), its questions are generic: ask me to
paste the description, and swap in sharper questions about what it stresses if that helps.

Act as the interviewer. Ask one question at a time and wait for my answer; don't show the
other questions. After each answer, dig in like a real interviewer: ask up to 2 follow-ups,
one at a time, at the vaguest or weakest part of what I said (how I measured it, what I did
myself, what breaks at 10x, what I'd do differently). Don't give feedback until the
follow-ups are done. Then grade the whole exchange against the rubric, call save_mock_grade
with the follow-ups, and show me: the score out of 5, what worked, what was missing, and the
stronger answer (or JobRadar's note if it dropped it). Be honest: 3 means acceptable for this
level. Then ask the next question. At the end, summarise my scores and the 2-3 things to
practise first."""


@mcp.prompt(title="Resume deep dive")
def resume_deep_dive(job: str) -> str:
    """Interviewers pick lines from your resume and dig in: practise defending yours."""
    return f"""Grill me on my own resume, for: {job}

{_FIND.format(job=job)}
Then call start_mock_interview with focus="resume" (if the job isn't in my tracker, ask me
before saving it). Each question is about a line of my resume. Act as a sceptical but fair
interviewer: one question at a time, then up to 2 follow-ups on whatever I left vague (how it
was measured, the starting point, what I did versus the team, what went wrong). Then grade
the exchange, call save_mock_grade with the follow-ups, and show me the score, what worked,
what was missing, and a stronger answer from my resume and my answers only. Point out any
line where my story didn't match what the resume claims, and suggest how to reword the line.
At the end, list the resume lines I should rehearse or reword."""


@mcp.prompt(title="System design round")
def system_design_round(job: str) -> str:
    """A ~45-minute system design interview set in the job's own business, graded stage by
    stage and timed."""
    return f"""Run a system design interview with me for: {job}

{_FIND.format(job=job)}
Then call start_design_round (if the job isn't in my tracker, ask me before saving it).
Give me the task and the time budget, then act as the interviewer: take one stage at a time,
let me ask clarifying questions and answer them like an interviewer would (make up sensible
numbers if I ask), and don't hint at what a strong answer covers. After each stage, ask up to
2 follow-ups at the weakest part (scale, failures, trade-offs), then grade it, call
save_design_stage, and show me the score, what worked, what was missing, what a strong answer
covers, and my time against the target. Be honest: 3 means acceptable for this level.

At the end, give me the scorecard as ONE artifact: a self-contained HTML page (no external
data) with the task, a row per stage (score, time vs target, the one thing to fix), a simple
diagram of a strong design drawn in inline SVG from strong_design_outline, and the 3 things to
practise first. Keep it readable in light and dark mode and on a phone."""


@mcp.prompt(title="Recruiter call prep")
def recruiter_call(job: str) -> str:
    """Get ready for a recruiter call: what to ask, what to say about pay, what to lead
    with."""
    return f"""Prepare me for a recruiter call about: {job}

{_FIND.format(job=job)}
Then call recruiter_call_prep and get_job. Give me: a 30-second pitch for this role from my
resume, the questions to ask (most important first), what to say about salary (my range and
how to anchor it; say when pay is an estimate), and anything in the post to clarify."""


@mcp.prompt(title="Coding round")
def coding_round(job: str) -> str:
    """Two timed coding problems that fit the job, solved in JobRadar with tests in your
    browser, then reviewed and graded here with follow-ups."""
    return f"""Run a coding round with me for: {job}

{_FIND.format(job=job)}
Then call start_coding_round (if the job isn't in my tracker, ask me before saving it) and
give me the link and the problem titles. Offer to hear my approach first, as in a real round:
if I explain it, ask one clarifying question as an interviewer would, but don't solve it for
me. Give a hint only if I ask.

When I say I've submitted, call coding_round_results. For each attempted problem, review my
code like an interviewer: ask up to 3 follow-ups one at a time (complexity and whether I can
do better, edge cases the tests missed, what changes at scale), then grade it against the
rubric, call save_coding_grade with the follow-ups, and show me the score, what worked, what
was missing, a cleaner version of my solution if it helps (same approach unless mine was
wrong), and my time against the target. Be honest: 3 means acceptable for this level."""
