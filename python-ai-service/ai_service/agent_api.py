"""One agent decision per request. Python never executes tools and never calls Laravel."""

from fastapi import APIRouter, Request

from ai_service.agent import StepRequest, agent_step

router = APIRouter(prefix="/agent", tags=["Agent"])


@router.post("/step")
def step(body: StepRequest, request: Request):
    return agent_step(body, request.app.state.rag.llm)
