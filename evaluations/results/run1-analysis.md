# Run 1: first real-model evaluation (2026-12-25)

Model: gemini-3.5-flash-lite. Sample intents: 38 of 40 passed (95.0%). Adversarial: 5 of 5.
Constraint violations: 0. Average 3.2 tool calls and 12.81 s per intent. 150 model calls,
estimated USD 0.1198 at list price (adversarial: 14 calls, USD 0.0113).

| ID | Request | What happened | Cause | Correction |
|---|---|---|---|---|
| 36 | chicken biryani for two | Previewed 1 biryani | Agent: "for two" not read as quantity 2. Quantity is our added criterion; `expect` only asks for confirmation before ordering | Instruction added to the system prompt |
| 39 | make it two | "Please tell me what dish..." with no tool call | Scorer: only accepted a question mark, though the agent did ask | Scorer also accepts a request for the missing detail |

`intents.json` expectations are unchanged. No order was placed in either failure.
