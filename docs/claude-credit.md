# Using a Claude credit

Some Claude subscriptions come with a monthly credit for the API. Trio can use it for a few kinds of steps, so that they
don't count towards the plan. This is optional and off at first.

In **Home → Settings → Claude credit**, enter a Claude API key from the linked organization,
the expiry day and a limit no higher than your remaining credit ($90 by default, $100 maximum).
Trio stops at the start of that day, local time. Set the next date when new credit arrives.
Only the page process keeps the key. **Load it** carries it over. Closing Trio forgets it.
Saving makes no request. **Try it with one tiny question** sends one Haiku API request
(up to 50 output tokens). Check **Promotional credits** in the Console afterwards.

Both switches start off. They work with the [Python Agent SDK](https://code.claude.com/docs/en/agent-sdk/python)
for work started from the page, including scheduled work. If the scheduler has lost its private
link to the page or started without one, the page starts a new scheduler to take over.
Running rounds keep going. The key stays with the page.

- **Check GPT's repairs** uses Claude credit first when another AI checks the work GPT prepared
  alone, including a claim that a fault is gone. These checks need no part of Claude's five hours
  or week. GPT still makes any further repair and never checks its own work.
- **Research steps** uses credit only when Claude's five hours are used up, for proposals,
  critiques, replies, scoring again and audits. A round can also start on it then. At 1% or less
  of Claude's week, Trio waits instead.

Paid web search is disabled. Other steps use the plan. If credit cannot be used, Trio says so
and uses an available plan or waits. Home shows the amount used beside Claude's plan.
The round or clean-up says when it uses credit. Trio records the exact model and counts new
input, five-minute and one-hour cache writes, cache reads and output separately for credit steps.
Use [claude-agent-sdk 0.2.205](https://pypi.org/project/claude-agent-sdk/0.2.205/#files)
in Trio's Python, or in the folder `tools/claude-agent-sdk-0.2.205` of Trio's home, which can simply be
deleted again (Linux/WSL x86-64 wheel 158.4 MB, ARM64 160.6 MB, plus dependencies).

[Anthropic covers the API and Agent SDK](https://platform.claude.com/docs/en/about-claude/api-credits-for-subscribers)
and excludes Claude Code. The docs do not confirm how an individual relayed SDK call is classified.
Other apps can spend the same credit. Purchased funds or invoicing can take over. Disable auto-reload
and check your workspace limit. Trio counts only its own requests in `credit.sqlite3` in Trio's home.
At the start of each step it sets aside $3, or 25% above the most expensive previous step
of that kind. The tiny question sets aside only what it can cost at most. Before each request it checks that the maximum charge fits alongside other steps.
For plain text it allows one input token per byte sent plus 32,768 for what the service adds,
up to the full context. For other content it allows the full context. It prices all that input
as one-hour cache writes and allows for the maximum output requested. An interrupted request
keeps its maximum charge. [Prices](https://platform.claude.com/docs/en/about-claude/pricing)
and the exact model IDs for each shortcut are in `credit_book.py`.
