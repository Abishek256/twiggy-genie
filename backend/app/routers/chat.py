import asyncio
import json
import logging

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import Field

from ..agent.core import conversation, run_turn
from ..agent.llm import LLM, get_llm
from ..deps import bearer_token, current_user
from ..models import User
from ..schemas import Strict

router = APIRouter(prefix="/api/chat")
log = logging.getLogger("twiggy.chat")


class ChatRequest(Strict):
    message: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = Field(None, min_length=8, max_length=64)
    # Set by a Confirm button: an explicit approval of exactly this preview.
    approve_confirmation_id: str | None = Field(None, max_length=40)


def _setup(req: ChatRequest, user: User, llm: LLM | None):
    if llm is None:
        raise HTTPException(503, "Set GEMINI_API_KEY in backend/.env and restart the server.")
    return conversation(user.id, req.conversation_id)


@router.post("")
async def chat(req: ChatRequest, user: User = Depends(current_user),
               token: str = Depends(bearer_token), llm: LLM | None = Depends(get_llm)):
    cid, state = _setup(req, user, llm)
    result = await run_turn(state, llm, token, req.message, req.approve_confirmation_id)
    return {"conversation_id": cid, **result}


@router.post("/stream")
async def chat_stream(req: ChatRequest, user: User = Depends(current_user),
                      token: str = Depends(bearer_token), llm: LLM | None = Depends(get_llm)):
    """Server-sent events: tool_start and tool_end as they happen, then the final result."""
    cid, state = _setup(req, user, llm)
    queue: asyncio.Queue[dict] = asyncio.Queue()

    async def work() -> None:
        try:
            result = await run_turn(state, llm, token, req.message,
                                    req.approve_confirmation_id, queue.put_nowait)
            queue.put_nowait({"type": "final", "conversation_id": cid, **result})
        except Exception:
            log.exception("Chat turn failed")
            queue.put_nowait({"type": "error", "message": "Something went wrong."})

    async def events():
        task = asyncio.create_task(work())
        while True:
            event = await queue.get()
            yield f"data: {json.dumps(event, default=str)}\n\n"
            if event["type"] in ("final", "error"):
                break
        await task

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache"})
