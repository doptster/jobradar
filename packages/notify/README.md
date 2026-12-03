# jobradar-notify

Sends a message to **you** (never to anyone else): the weekly digest and its test message.

| Notifier | How | Secret (env only) |
|---|---|---|
| `email` | SMTP with STARTTLS, e.g. Gmail (`smtp.gmail.com:587`) using the same app password as email import | `JOBRADAR_IMAP_PASSWORD` |
| `telegram` | Bot API `sendMessage` to your chat id | `JOBRADAR_TELEGRAM_TOKEN` |

Contract: `Notifier.send(subject, text, html=None)`; raises `NotifyError` with a readable
reason on failure. Add another channel by registering a class under the
`jobradar.notifiers` entry point.
