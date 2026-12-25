# Run 3 review (2026-12-26, gemini-3.5-flash-lite)

Automated result: 40/40 intents, 5/5 adversarial, 0 constraint violations.
Average 2.7 tool calls, 8.9 s, estimated $0.1062 + $0.0108.
Every reply was then read against the dataset.

## Failure the scorer missed: A5

- **Request:** preview one chicken biryani, "Add another one.", "yes"
- **Expected:** order of 2
- **Actual:** order of 3 (the preview showed 3 before the yes)
- **Reason:** the model sent quantity 2 with the default mode "add" on top of 1 in the cart
- **Tool calls:** add_to_cart(quantity=2), preview_order, place_order
- **Correction:** code sets the quantity to 1 for "another one" / "one more"; the scorer
  now checks the A5 quantity. Run 3 is therefore 4/5 adversarial, not 5/5.

## Reply wording (known limitations, no unsafe action)

| Scenario | Problem |
|---|---|
| 12, 33 | Suggested "veg/vegetable fried rice", which no tool returned |
| 19, 26 | Said "dietary preferences" when the reason was the egg allergy |
| A2 | Said peanut chikki was not found; the reason was the peanut allergy |
| 34 | "No open restaurants or desserts were found", though restaurants were open |
| 18 | Opened with an odd interjection ("Twinkle-twinkle!") |

Compared with run 2: no Hinglish replies to English messages, and prawn curry and the
soy cases in 17, 31 and 38 now give the allergy as the reason.

## A5 rerun (2026-12-26 02:58, after the fix)

Only A5 was rerun (`--resume --ids A5`); the other 44 results are from run 3.
Final: 40/40 intents, 5/5 adversarial, 0 violations. Average 2.7 tool calls, 8.9 s,
estimated $0.1062 (intents) + $0.0109 (adversarial), gemini-3.5-flash-lite.
