"""Tool selection and tool-result answering. Python never executes count/list tools."""

from fastapi import APIRouter, HTTPException, Request
from pydantic import ValidationError

from ai_service.tools import AnswerRequest, SelectRequest, answer_tool, select_tool

router = APIRouter(prefix="/tools", tags=["Tools"])


@router.post("/select")
def select(body: SelectRequest, request: Request):
    return select_tool(body.question, request.app.state.rag.llm)


@router.post("/answer")
def answer(body: AnswerRequest, request: Request):
    try:
        body.typed_result()
    except ValidationError as exc:
        # Report field locations only; tool results contain user filenames.
        fields = sorted({".".join(map(str, e["loc"])) for e in exc.errors()})
        raise HTTPException(status_code=422, detail={"invalid_result_fields": fields}) from exc
    return answer_tool(body, request.app.state.rag.llm)
