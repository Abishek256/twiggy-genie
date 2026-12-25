
from pathlib import Path
import httpx

env = dict(
    line.split("=", 1)
    for line in Path(".env").read_text().splitlines()
    if "=" in line and not line.startswith("#")
)

r = httpx.get(
    "https://generativelanguage.googleapis.com/v1beta/models",
    headers={
        "x-goog-api-key": env["GEMINI_API_KEY"].strip()
    },
    params={"pageSize": 100},
    timeout=30
)

print(r.status_code)

for m in r.json().get("models", []):
    if "generateContent" in m.get("supportedGenerationMethods", []):
        print(m["name"])

if r.is_error:
    print(r.json())
