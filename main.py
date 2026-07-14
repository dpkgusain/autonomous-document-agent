import os
import re
import uuid

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from agent import plan_document, draft_content, build_docx

load_dotenv()

app = FastAPI()


class AgentRequest(BaseModel):
    request: str


@app.post("/agent")
def run_agent(payload: AgentRequest):
    if not payload.request.strip():
        raise HTTPException(400, "request cannot be empty")

    try:
        plan, tool_calls_made = plan_document(payload.request)
        sections = draft_content(plan, tool_calls_made)

        title = plan.get("title") or "document"
        doc_type = plan.get("document_type") or "business_document"

        filename = re.sub(r"[^a-zA-Z0-9]+", "_", title).strip("_").lower()[:50] + f"_{uuid.uuid4().hex[:6]}.docx"
        path = f"outputs/{filename}"
        build_docx(title, doc_type, plan.get("assumptions", []), sections, path)
    except Exception as e:
        raise HTTPException(502, f"agent failed: {e}")

    tasks = plan.get("tasks", [])

    return {
        "summary": f"Generated {doc_type} '{title}' with {len(sections)} sections"
                   + (f", made {len(tool_calls_made)} tool call(s)" if tool_calls_made else ""),
        "tasks": tasks,
        "plan": plan,
        "tool_calls": tool_calls_made,
        "download_url": f"/download/{filename}",
    }


@app.get("/download/{filename}")
def download(filename: str):
    filename = os.path.basename(filename)
    path = f"outputs/{filename}"
    if not os.path.exists(path):
        raise HTTPException(404, "not found")
    return FileResponse(path, filename=filename)
