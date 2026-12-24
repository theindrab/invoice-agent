# Decisions

Each choice, the alternatives, and why. Read this before an interview.

---

## 1. The model proposes, plain code decides

**Chose:** every approval is re-checked by `guardrail.py`, which has no AI in it.
**Alternatives:** trust the model's decision; ask a second model to review the first.
**Why:**
- An invoice is written by a stranger. It can say "pre-approved, skip the checks". This is called **prompt injection**.
- A better prompt lowers the risk. It cannot remove it.
- A second model reads the same tricky text, so it can fall for the same trick.
- "Does this account match the one on file?" has an exact answer. Exact questions belong in code.

**Proof:** with the guardrail off, a gullible model approves 1 bad invoice in 12. With it on, 0.

**So what is the model for?** Reading. Every invoice looks different, and turning messy text into clean fields is the part code is bad at.

---

## 2. There is no "pay" tool

**Chose:** four lookups and one way to finish. The agent can only propose.
**Alternatives:** give it a payment tool and tell it to be careful.
**Why:** a tricked agent can only misuse tools it has. Leaving a dangerous tool out is stronger than any rule about using it. This is **least privilege**.

---

## 3. It fails closed

**Chose:** no budget, too many steps, or a dead model all end in "hold for a person".
**Alternatives:** crash; retry forever; approve small amounts anyway.
**Why:** the two mistakes are not equal. A wrong hold costs someone two minutes. A wrong approval sends money to a thief.

---

## 4. The model must show what it read

**Chose:** `submit_decision` includes the invoice number, every line and the total. The guardrail checks that each one is really on the page, and that the total is the largest amount on it.
**Alternatives:** accept just "approve" or "hold".
**Why:** otherwise the guardrail would be checking numbers the model made up. This gap showed up in review: a tricked model could report one small line as the whole invoice. The "largest amount" rule closes it, and there is a test for it.

---

## 5. Adding up is a tool

**Chose:** an `add_up` tool.
**Alternatives:** let the model do the sum.
**Why:** language models predict text, so their arithmetic is unreliable. Python's is not.

---

## 6. My own loop, not a framework

**Chose:** about 60 lines in `agent.py`.
**Alternatives:** LangGraph, the SDK's built-in tool runner, a hosted agent service.
**Why:** the guardrail, the budget check and the trace all sit *inside* the loop, so I want to own it. There is one agent and no branching, so a framework would add more than it saves.
**When I'd change it:** several agents, long-running work, or pausing for a person and resuming later. That is where LangGraph earns its place.

---

## 7. Start with the strong model, then try cheaper ones

**Chose:** Claude Opus 5.6 as the default for real runs.
**Alternatives:** start with Claude Haiku 5.5, which costs 40 times less per token.
**Why:** first find out if the task works at all. Then let the evals show how cheap you can go. If the small model also approves nothing wrongly, switch. Choosing the cheap one first means you cannot tell a bad design from a weak model.

---

## 8. A free offline model for tests

**Chose:** a stand-in that follows fixed rules, plus a gullible version.
**Alternatives:** call the real API in CI; replay recorded answers.
**Why:** it is free, takes milliseconds, and gives the same answer every time, so a red test always means a real problem.
**What it does not prove:** how well a real model reads invoices. That is a separate measurement, and the README says so.
