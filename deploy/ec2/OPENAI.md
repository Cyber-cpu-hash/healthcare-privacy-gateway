# OpenAI setup

The existing `/generate` endpoint can use the OpenAI Responses API. Its masking,
policy blocking, PostgreSQL audit requirement, durable duplicate prevention and
per-tester daily attempt quota apply to both providers. No automatic fallback occurs.
The frontend's Cloud summary workflow uses whichever provider the server selects.

Use a dedicated OpenAI project and restricted key permitting Responses creation.
Configure the project's IP allowlist for the server's outbound Elastic IP
`32.189.183.129/32`, a hard spending limit, and usage alerts in OpenAI Platform.
These account settings must be verified separately from application configuration.

Edit `sudoedit /etc/healthcare-gateway.env` on EC2, preserving other settings:

```dotenv
GENERATION_PROVIDER=openai
OPENAI_ENABLED=true
OPENAI_MODEL=gpt-4.1-mini-2025-04-14
OPENAI_DAILY_REQUESTS_PER_TESTER=100
OPENAI_API_KEY=REPLACE_LOCALLY_ONLY
```

Never put the real key in Git, chat, frontend code or shell command arguments.
Keep the environment file root-owned with permissions 600. Restart
`sudo systemctl restart healthcare-gateway` after changes. To disable cloud calls,
set `OPENAI_ENABLED=false` and restart. Switching back requires setting
`GENERATION_PROVIDER=bedrock` and the existing Bedrock settings.

Only the allowlisted snapshot above is supported initially. The request sends
masked text and a fixed summary instruction, with no project name, token map,
tester credentials, conversation history or tools. It uses `store=false`, a
512-token output cap, a 45,000-byte masked input cap, a bounded response read,
verified TLS to a fixed destination, and a 25-second process deadline. There are
no redirects or automatic retries. Failed/ambiguous calls consume an attempt;
timeouts do not guarantee cancellation or absence of charges at the provider.

`store=false` is not Zero Data Retention. Continue synthetic/de-identified demo
testing. Evaluate summary accuracy before expanding usage. Logs contain bounded
model/request identifiers and usage, never note text or credentials.

References: [Responses guide](https://developers.openai.com/api/docs/guides/text),
[data controls](https://developers.openai.com/api/docs/guides/your-data).
