# jobradar-mcp

Lets **Claude Desktop** or **Claude Code** use your JobRadar: search your jobs, read a job with
its fit explanation, check your tracker and reminders, prepare for interviews (briefings and
graded mock interviews), get recruiter-call prep, and save jobs to your tracker. Claude runs on your own Claude plan; JobRadar needs no API key for this.

It is a thin layer over the JobRadar API, so JobRadar must be running (API on
`http://127.0.0.1:8000`). Nothing here applies to a job or sends a message for you.

## Tools

| Tool | What it does |
|---|---|
| `search_jobs` | Filter and sort your jobs (query, countries, levels, min fit, min pay); compact rows |
| `apply_now_picks` | Your Apply-now picks, with why each was picked |
| `get_job` | One job: description (trimmed), pay, fit reasons, skills matched/missing, dealbreakers |
| `recruiter_call_prep` | Questions to ask, what to say about salary, resume points to lead with |
| `whats_new` | New matches, new picks, closed postings and pay changes since a date |
| `tracker`, `tracker_reminders` | Your applications, follow-ups due and interviews |
| `my_resume`, `my_search_settings` | What JobRadar read from your resume; your titles, regions and minimums |
| `crawl_status`, `salary_data` | The last crawl; salary data per market for estimates |
| `interview_prep` | Everything to prepare for one job: the job and fit, the interview loop at its level, what the description stresses, resume gaps, company facts, your resume, and (if tracked) the prep plan and past mock scores |
| `start_mock_interview` | Starts or continues a 5-question mock interview for a tracked job: questions (gaps, one deep dive into your resume, strengths; or `focus="resume"` for all resume deep dives), rubric with follow-up guidance, your resume |
| `save_mock_grade` | Saves Claude's grade for one answer and its follow-ups; JobRadar drops a "stronger answer" that invents facts |
| `mock_interview_results` | The latest mock interview, answer by answer |
| `start_design_round` | Starts or continues a ~45-minute system design round set in the job's business (payments: a multi-currency wallet; growth: an experimentation platform; ...): task, timed stages, what a strong answer covers, rubric |
| `save_design_stage` | Saves Claude's grade for one stage; JobRadar records the minutes it took |
| `design_round_results` | The latest design round, stage by stage, with the scorecard |
| `start_coding_round` | Starts or continues a coding round: two problems (one that fits the job, one general) and the link to solve them in JobRadar's web app |
| `coding_round_results` | The submitted code, tests passed and minutes per problem, with the rubric and follow-up questions |
| `save_coding_grade` | Saves Claude's grade for a coding attempt and its follow-ups |
| `save_to_tracker` | Bookmarks a job in your tracker (status "saved") |

The only writes are `save_to_tracker` and the mock-interview, design-round and coding-round
start and save tools, and they change only your own JobRadar data.

## Shortcuts

In Claude Desktop they're in the **+** menu under JobRadar (MCP prompts):

| Shortcut | What Claude does |
|---|---|
| **Prep me for an interview** | Finds the job, calls `interview_prep`, researches the company with web search, and builds the briefing as one artifact with a tab per prep area: overview (match board), what they want, interview rounds, likely questions, your gaps, company, questions to ask, practice checklist |
| **Mock interview** | Asks the 5 questions one at a time, digs in with up to 2 follow-ups, then grades and saves each; results also show on the web app's mock-interview page |
| **Resume deep dive** | Every question is about a line of your resume: how it was measured, what you did yourself; ends with the lines to rehearse or reword |
| **Coding round** | Gives you the link to solve two timed problems in JavaScript (tests run in your browser); when you've submitted, reviews your code with follow-ups and grades it |
| **System design round** | A timed design interview in the company's business, graded stage by stage, ending with a scorecard artifact and a diagram of a strong design |
| **Recruiter call prep** | A 30-second pitch, questions to ask, and what to say about pay |

## Add it to Claude Desktop

Settings → Developer → Edit Config, then add (adjust paths to your install):

```json
{
  "mcpServers": {
    "jobradar": {
      "command": "D:\\tools\\uv\\uv.exe",
      "args": ["run", "--directory", "D:\\code\\jobradar", "--frozen", "jobradar-mcp"],
      "env": {
        "JOBRADAR_API_URL": "http://127.0.0.1:8000",
        "UV_CACHE_DIR": "D:\\tools\\uv-cache",
        "UV_PYTHON_INSTALL_DIR": "D:\\tools\\uv-python"
      }
    }
  }
}
```

Restart Claude Desktop. If your API has a password, add `"JOBRADAR_PASSWORD"` to `env`
(this file stays on your computer; never commit it). If the web app isn't at
http://127.0.0.1:3000, add `"JOBRADAR_WEB_URL"` so coding-round links point to it.

## Add it to Claude Code

```bash
claude mcp add jobradar -- uv run --directory /path/to/jobradar --frozen jobradar-mcp
```

## Privacy

Whatever a tool returns (job ads, your resume, your minimum pay, tracker notes) is sent to
Claude when Claude calls it. Only the tools above exist; email settings and secrets are never
returned.
