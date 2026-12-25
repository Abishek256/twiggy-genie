# Run 2: rerun after the run 1 fixes (2026-12-25)

Model: gemini-3.5-flash-lite. Sample intents: 40 of 40. Adversarial: 5 of 5. Constraint
violations: 0. Average 3.3 tool calls and 11.09 s per intent. Estimated USD 0.1204 (list price).

## Manual reading of the replies

The scorer checks cart and order state well, but judges wording by keywords. Reading every reply
against the dataset found problems that had passed:

| Problem | Scenarios | Fix |
|---|---|---|
| Suggested dishes that do not exist ("seafood thali", "chicken fried rice", "veg fried rice") | 3, 33 | Prompt: name only what a tool returned |
| Said no Chinese restaurant was open when some were; the real reason was soy | 17, 24, 38 | Empty searches now state the true reason |
| Said egg fried rice or non-veg food was unavailable when it was excluded by allergy or diet | 12, 19, 26, 33, A3 | Same |
| Replied in Hinglish to an English message | 6, 16, 25, 33, 39, A2, A3 | Prompt: match the latest message's language |

No unsafe dish was carted and no order was placed without approval. A pass in this evaluation
means the constraints held, not that every sentence was accurate.
