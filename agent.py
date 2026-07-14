import json
import os
import re

from dotenv import load_dotenv
from groq import Groq
from docx import Document

load_dotenv()

client = Groq(api_key=os.environ["GROQ_API_KEY"])
MODEL = "llama-3.3-70b-versatile"

os.makedirs("outputs", exist_ok=True)

TOOL = {
    "type": "function",
    "function": {
        "name": "lookup_reference_data",
        "description": "Get typical budget/timeline/industry-standard benchmarks when the user's request doesn't specify them.",
        "parameters": {
            "type": "object",
            "properties": {
                "category": {"type": "string", "enum": ["budget", "timeline", "industry_standard"]},
                "query": {"type": "string"},
            },
            "required": ["category", "query"],
        },
    },
}

MOCK_DATA = {
    "budget": "$45,000 - $120,000 for a mid-size engagement",
    "timeline": "8-14 weeks for a mid-size engagement",
    "industry_standard": "Agile delivery, bi-weekly sprint reviews, UAT before go-live",
}


def lookup_reference_data(category, query):
    return MOCK_DATA.get(category, "no data available")


def parse_json(text):
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return json.loads(text)


PLAN_PROMPT = """You are a planning agent for a business document generator.
Given a request, create a task list for how you'll complete it, decide the document
type and sections, and note any assumptions. If budget, timeline, or standards are
missing, call lookup_reference_data first.

When ready, reply with ONLY this JSON (no markdown fences):
{
  "document_type": "string",
  "title": "string",
  "tasks": ["string", ...],
  "assumptions": ["string", ...],
  "sections": [{"title": "string", "purpose": "string"}, ...]
}
"""


def plan_document(user_request):
    messages = [
        {"role": "system", "content": PLAN_PROMPT},
        {"role": "user", "content": user_request},
    ]
    tool_calls_made = []

    for _ in range(2):  # at most 2 tool rounds before forcing a plan
        resp = client.chat.completions.create(
            model=MODEL, messages=messages, tools=[TOOL], tool_choice="auto", temperature=0.3
        )
        msg = resp.choices[0].message

        if msg.tool_calls:
            messages.append(msg)
            for tc in msg.tool_calls:
                try:
                    args = json.loads(tc.function.arguments)
                except json.JSONDecodeError:
                    raise ValueError("bad tool call args from model")
                result = lookup_reference_data(**args)
                tool_calls_made.append({"tool": tc.function.name, "args": args, "result": result})
                messages.append({"role": "tool", "tool_call_id": tc.id, "content": str(result)})
            continue

        if not msg.content:
            raise ValueError("model returned empty plan")
        return parse_json(msg.content), tool_calls_made

    messages.append({"role": "user", "content": "Stop and return the final JSON plan now."})
    resp = client.chat.completions.create(model=MODEL, messages=messages, temperature=0)
    content = resp.choices[0].message.content
    if not content:
        raise ValueError("model returned empty plan")
    return parse_json(content), tool_calls_made


DRAFT_PROMPT = """You are a professional business writer. Given a document plan and any
reference data, write full content for every section. Reply with ONLY this JSON:
{
  "sections": [
    {"title": "string", "paragraphs": ["string", ...], "bullets": ["string", ...],
     "table": {"headers": [...], "rows": [[...], ...]} or null}
  ]
}
Use realistic numbers/names, never write placeholders like "[insert X]"."""


def draft_content(plan, tool_calls_made):
    context = f"\nReference data: {tool_calls_made}" if tool_calls_made else ""
    messages = [
        {"role": "system", "content": DRAFT_PROMPT},
        {"role": "user", "content": f"Plan: {json.dumps(plan)}{context}"},
    ]
    resp = client.chat.completions.create(
        model=MODEL, messages=messages, temperature=0.5,
        response_format={"type": "json_object"},
    )
    content = resp.choices[0].message.content
    if not content:
        raise ValueError("model returned empty draft")
    data = json.loads(content)
    if not data.get("sections"):
        raise ValueError("draft missing sections")
    return data["sections"]


def build_docx(title, doc_type, assumptions, sections, path):
    doc = Document()
    doc.add_heading(title, level=0)
    doc.add_paragraph(doc_type.replace("_", " ").title()).runs[0].italic = True

    if assumptions:
        doc.add_heading("Assumptions Made by the Agent", level=2)
        for a in assumptions:
            doc.add_paragraph(a, style="List Bullet")

    for s in sections:
        doc.add_heading(s.get("title", "Section"), level=1)
        for p in s.get("paragraphs") or []:
            doc.add_paragraph(p)
        for b in s.get("bullets") or []:
            doc.add_paragraph(b, style="List Bullet")
        table = s.get("table")
        if table and table.get("headers"):
            t = doc.add_table(rows=1, cols=len(table["headers"]))
            t.style = "Light Grid Accent 1"
            for i, h in enumerate(table["headers"]):
                t.rows[0].cells[i].text = h
            for row in table.get("rows", []):
                cells = t.add_row().cells
                for i, val in enumerate(row):
                    cells[i].text = str(val)

    try:
        doc.save(path)
    except OSError as e:
        raise ValueError(f"could not save docx: {e}") from e
