# Autonomous Document Agent

Takes a natural language request, builds a task list + document plan (LLM decides type,
sections, and whether to call `lookup_reference_data` for missing budget/timeline),
drafts the content, and generates a `.docx`.

`main.py` — API routes. `agent.py` — planning, tool calling, drafting, docx build.

## Setup
```bash
pip install -r requirements.txt
cp .env.example .env   # add your free Groq key from console.groq.com
uvicorn main:app --reload
```

## Test 1 — standard request
```bash
curl -X POST localhost:8000/agent -H "Content-Type: application/json" \
  -d '{"request": "Create meeting minutes for our sprint planning meeting today"}'
```

## Test 2 — complex/ambiguous request (triggers the tool call)
```bash
curl -X POST localhost:8000/agent -H "Content-Type: application/json" \
  -d '{"request": "Draft a project proposal for a new client, budget and timeline not decided yet"}'
```
Response includes `tasks`, `plan`, `tool_calls`, and `download_url` — GET the download URL to fetch the `.docx`.

## The improvement: tool calling
`lookup_reference_data` is exposed to the model as a function-calling tool. When the
request is missing something concrete (budget, timeline), the LLM decides on its own to
call it during planning, and the result feeds into both the stated assumptions and the
drafted numbers. Chose this over reflection/retry because the JD lists "tool
orchestration" as its own scored criterion.

## Tradeoff
Two LLM calls (plan, then draft all sections at once) instead of a full agent loop or
one call per section — simpler and faster to build/demo, less flexible if this grew to
handle many more tools or very long documents.
