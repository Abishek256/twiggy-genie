"""Chat with Genie in the terminal. The API server must be running.

    python -m scripts.chat --diet veg --city Bengaluru --allergens peanut
"""

import argparse

import httpx

parser = argparse.ArgumentParser()
parser.add_argument("--url", default="http://127.0.0.1:8000")
parser.add_argument("--diet", default="veg", choices=["veg", "jain", "eggetarian", "nonveg"])
parser.add_argument("--city", default="Bengaluru")
parser.add_argument("--allergens", nargs="*", default=[])
parser.add_argument("--budget", type=int)
args = parser.parse_args()

http = httpx.Client(base_url=args.url, timeout=180)
response = http.post("/api/eval/token", json={
    "diet": args.diet, "city": args.city, "allergens": args.allergens, "budget": args.budget})
response.raise_for_status()
http.headers["Authorization"] = f"Bearer {response.json()['token']}"
conversation_id = None
print(f"Genie ready ({args.diet}, {args.city}, avoid: {args.allergens or 'nothing'}). "
      "Type 'exit' to quit.")

while (message := input("\nYou: ").strip()) != "exit":
    if not message:
        continue
    r = http.post("/api/chat", json={"message": message, "conversation_id": conversation_id})
    if r.is_error:
        print("Error:", r.status_code, r.text)
        continue
    data = r.json()
    conversation_id = data["conversation_id"]
    for step in data["trace"]:
        print(f"  [{step['tool']} {'ok' if step['ok'] else step['error']} {step['ms']}ms]")
    print("Genie:", data["reply"])
