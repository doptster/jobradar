# jobradar-mcp

Lets **Claude Desktop** or **Claude Code** use your JobRadar: search your jobs, read a job with
its fit explanation, check your tracker and reminders, get recruiter-call prep, and save jobs
to your tracker. Claude runs on your own Claude plan; JobRadar needs no API key for this.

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
| `save_to_tracker` | The only write: bookmarks a job in your tracker (status "saved") |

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
(this file stays on your computer; never commit it).

## Add it to Claude Code

```bash
claude mcp add jobradar -- uv run --directory /path/to/jobradar --frozen jobradar-mcp
```

## Privacy

Whatever a tool returns (job ads, your resume, your minimum pay, tracker notes) is sent to
Claude when Claude calls it. Only the tools above exist; email settings and secrets are never
returned.
