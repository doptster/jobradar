# ADR 0002: Assisted apply, no automatic submission

- **Status:** accepted
- **Context:** LinkedIn, JobStreet and similar platforms forbid automated applications and
  restrict accounts that send them. Mass-applying also hurts response rates.
- **Decision:** JobRadar generates a tailored resume, cover letter and answers. The user
  always submits. LinkedIn and Indeed scraping is opt-in and off by default.
- **Consequences:** There is no account risk, and each application gets a human review.
