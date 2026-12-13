import base64
import io
import json
import os
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Dict, Type, TypeVar

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from openai import AsyncOpenAI
from pydantic import BaseModel, ValidationError

from demo_data import DEMO_SESSION, SAMPLE_PPT_A, SAMPLE_PRESETS, SAMPLE_PRIVATE_A, SAMPLE_RESUME_A
from prompts import (
    build_blind_reanswer_messages,
    build_interviewer_messages,
    build_summary_messages,
    build_thread_diagnosis_messages,
)
from schemas import (
    DiagnoseSummaryRequest,
    DiagnoseThreadRequest,
    InterviewNextRequest,
    MinefieldSummaryResponse,
    ReanswerGradeRaw,
    ReanswerGradeRequest,
    ReanswerGradeResponse,
    STAGE_SPECS,
    ThreadDiagnosisRaw,
    ThreadDiagnosisResponse,
    compute_next_step,
    compute_reanswer_verdict,
)

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env.local")
load_dotenv(BASE_DIR / ".env")

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "dashscope").strip().lower()
if LLM_PROVIDER == "gemini":
    API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
    BASE_URL = os.getenv("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/").strip()
    EXTRA_BODY: Dict[str, Any] = {}
else:
    API_KEY = os.getenv("DASHSCOPE_API_KEY", "").strip()
    BASE_URL = os.getenv("DASHSCOPE_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1").strip()
    EXTRA_BODY = {"enable_thinking": False}

INTERVIEWER_MODEL = os.getenv("INTERVIEWER_MODEL", "deepseek-v4.1-flash").strip()
EVALUATOR_MODEL = os.getenv("EVALUATOR_MODEL", "deepseek-v4.1-flash").strip()
INTERVIEWER_REASONING_EFFORT = os.getenv(
    "INTERVIEWER_REASONING_EFFORT", "low" if LLM_PROVIDER == "gemini" else ""
).strip().lower()
EVALUATOR_REASONING_EFFORT = os.getenv(
    "EVALUATOR_REASONING_EFFORT", "low" if LLM_PROVIDER == "gemini" else ""
).strip().lower()
GEMINI_ASR_KEY = os.getenv("GEMINI_API_KEY", "").strip()
ASR_MODEL = os.getenv("ASR_MODEL", "gemini-3.5-flash").strip()

DAILY_GLOBAL_LIMIT = int(os.getenv("DAILY_GLOBAL_LIMIT", "3000"))
PER_IP_DAILY_LIMIT = int(os.getenv("PER_IP_DAILY_LIMIT", "600"))
PER_IP_MINUTE_LIMIT = int(os.getenv("PER_IP_MINUTE_LIMIT", "60"))
ENABLE_DEBUG_LOG = os.getenv("ENABLE_DEBUG_LOG", "1").strip() == "1"
DEBUG_LOG_DIR = BASE_DIR / "debug_logs"


def _append_debug_log(event_type: str, payload: Dict[str, Any]) -> None:
    if not ENABLE_DEBUG_LOG:
        return
    try:
        DEBUG_LOG_DIR.mkdir(exist_ok=True)
        record = {
            "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
            "event": event_type,
            **payload,
        }
        with (DEBUG_LOG_DIR / "latest.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception:
        pass

client = AsyncOpenAI(
    api_key=API_KEY or "MISSING_KEY",
    base_url=BASE_URL,
    timeout=40.0,
    max_retries=0,
)

app = FastAPI(title="CS/AI 保研模拟面试官", version="1.0.0")

# ---------------- 内存双层限流（适配校园网 NAT 共享出口 IP，需 uvicorn 单 worker） ----------------
_ip_minute_hits: Dict[str, deque] = defaultdict(deque)
_ip_day_hits: Dict[str, int] = defaultdict(int)
_global_day_hits: int = 0
_current_day: str = time.strftime("%Y-%m-%d")


def _get_client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for", "")
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _check_rate_limit(request: Request) -> None:
    global _global_day_hits, _current_day
    today = time.strftime("%Y-%m-%d")
    if today != _current_day:
        _current_day = today
        _ip_day_hits.clear()
        _global_day_hits = 0

    if _global_day_hits >= DAILY_GLOBAL_LIMIT:
        raise HTTPException(status_code=429, detail="全站今日演示额度已达上限，请明天再试。")

    ip = _get_client_ip(request)
    now = time.time()
    q = _ip_minute_hits[ip]
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= PER_IP_MINUTE_LIMIT:
        raise HTTPException(status_code=429, detail="请求过于频繁，请稍候 1 分钟再试。")

    if _ip_day_hits[ip] >= PER_IP_DAILY_LIMIT:
        raise HTTPException(status_code=429, detail="当前网络今日调用次数已达上限。")

    q.append(now)
    _ip_day_hits[ip] += 1
    _global_day_hits += 1


def _require_api_key() -> None:
    if not API_KEY:
        raise HTTPException(status_code=500, detail=f"服务端未配置 {LLM_PROVIDER.upper()} API_KEY")


T = TypeVar("T", bound=BaseModel)


async def _call_json_with_retry(
    messages: list,
    schema_cls: Type[T],
    model: str = EVALUATOR_MODEL,
    temperature: float = 0.15,
) -> T:
    """调用 chat 模型 JSON 模式 + Pydantic v2 严格校验，失败或超时自动回退快速模型重试 1 次。"""
    last_err: Any = None
    fallback_model = ASR_MODEL if (LLM_PROVIDER == "gemini" and ASR_MODEL) else model
    for attempt in range(2):
        cur_model = model if attempt == 0 else fallback_model
        try:
            kwargs: Dict[str, Any] = {
                "model": cur_model,
                "messages": messages,
                "temperature": temperature,
                "response_format": {"type": "json_object"},
            }
            if EVALUATOR_REASONING_EFFORT and cur_model == model:
                kwargs["reasoning_effort"] = EVALUATOR_REASONING_EFFORT
            if EXTRA_BODY:
                kwargs["extra_body"] = EXTRA_BODY
            resp = await client.chat.completions.create(**kwargs)
            raw_text = (resp.choices[0].message.content or "").strip()
            # 容错剥离偶发的 ```json 包裹
            if raw_text.startswith("```"):
                raw_text = raw_text.strip("`")
                if raw_text.startswith("json"):
                    raw_text = raw_text[4:].strip()
            data = json.loads(raw_text)
            return schema_cls.model_validate(data)
        except (json.JSONDecodeError, ValidationError, Exception) as exc:
            last_err = exc
            if attempt == 0:
                messages = messages + [
                    {
                        "role": "user",
                        "content": f"上一次输出未通过严格 JSON 校验（错误：{str(exc)[:180]}）。请严格按要求的 JSON 字段与类型重新输出纯 JSON 对象。",
                    }
                ]
    raise HTTPException(status_code=502, detail=f"模型结构化输出解析失败：{str(last_err)[:200]}")


# ---------------- API 路由 ----------------


@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "provider": LLM_PROVIDER,
        "interviewer_model": INTERVIEWER_MODEL,
        "evaluator_model": EVALUATOR_MODEL,
        "interviewer_reasoning_effort": INTERVIEWER_REASONING_EFFORT or None,
        "evaluator_reasoning_effort": EVALUATOR_REASONING_EFFORT or None,
        "has_api_key": bool(API_KEY),
    }


@app.get("/api/samples")
async def get_samples():
    return {
        "resume": SAMPLE_RESUME_A,
        "ppt_notes": SAMPLE_PPT_A,
        "private_materials": SAMPLE_PRIVATE_A,
        "presets": SAMPLE_PRESETS,
    }


@app.get("/api/demo-session")
async def get_demo_session():
    """返回内置脱敏已答崩演示场次，评委 30 秒直达漏洞卡重答（重答仍真实调用盲评接口）。"""
    return DEMO_SESSION


MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
TARGET_MAX_CHARS = {"resume": 11500, "ppt": 7500, "private": 14500}


def _extract_text_from_upload(filename: str, data: bytes, target: str) -> str:
    ext = Path(filename or "").suffix.lower()
    if ext in {".txt", ".md"}:
        for enc in ("utf-8", "gb18030", "latin-1"):
            try:
                return data.decode(enc)
            except UnicodeDecodeError:
                continue
        return data.decode("utf-8", errors="ignore")

    if ext == ".pdf":
        import pymupdf

        parts = []
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            total_pages = len(doc)
            for idx, page in enumerate(doc, start=1):
                txt = (page.get_text("text") or "").strip()
                if txt:
                    if target == "ppt" and total_pages > 1:
                        parts.append(f"[第 {idx} 页]\n{txt}")
                    else:
                        parts.append(txt)
        return "\n\n".join(parts)

    if ext == ".pptx":
        from pptx import Presentation

        prs = Presentation(io.BytesIO(data))
        slides = []
        for idx, slide in enumerate(prs.slides, start=1):
            lines = []
            for shape in slide.shapes:
                if getattr(shape, "has_text_frame", False) and shape.text_frame:
                    t = shape.text_frame.text.strip()
                    if t:
                        lines.append(t)
                if getattr(shape, "has_table", False) and shape.table:
                    for row in shape.table.rows:
                        row_txt = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
                        if row_txt:
                            lines.append(row_txt)
            if lines:
                slides.append(f"[第 {idx} 页]\n" + "\n".join(lines))
        return "\n\n".join(slides)

    if ext == ".docx":
        from docx import Document

        doc = Document(io.BytesIO(data))
        lines = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
        for tbl in doc.tables:
            for row in tbl.rows:
                row_txt = " | ".join(c.text.strip() for c in row.cells if c.text.strip())
                if row_txt:
                    lines.append(row_txt)
        return "\n".join(lines)

    raise HTTPException(
        status_code=400,
        detail="不支持该文件格式，请上传 .pdf / .pptx / .docx / .txt / .md 文件。",
    )


@app.post("/api/parse-file")
async def parse_uploaded_file(
    request: Request,
    file: UploadFile = File(...),
    target: str = Form("resume"),
):
    """解析上传的简历 / PPT / 实验笔记文件为纯文本，供前端填入编辑框。"""
    _check_rate_limit(request)
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="上传的文件为空。")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="文件过大，请控制在 10MB 以内。")

    try:
        text = _extract_text_from_upload(file.filename or "", data, target).strip()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"文件解析失败：{str(exc)[:120]}")

    if len(text) < 5:
        raise HTTPException(
            status_code=400,
            detail="未从文件中提取到文字（可能是纯图片扫描件），请直接粘贴文本。",
        )

    max_chars = TARGET_MAX_CHARS.get(target, 11500)
    truncated = len(text) > max_chars
    if truncated:
        text = text[:max_chars]

    return {
        "filename": file.filename or "uploaded",
        "text": text,
        "chars": len(text),
        "truncated": truncated,
    }


MAX_AUDIO_BYTES = 15 * 1024 * 1024  # 15 MB


@app.post("/api/asr")
async def transcribe_audio(
    request: Request,
    audio: UploadFile = File(...),
):
    """服务端语音转文字（调用 Gemini 原生多模态音频理解，国内无代理可用，保留中英 CS 术语）。"""
    _check_rate_limit(request)
    if not GEMINI_ASR_KEY:
        raise HTTPException(status_code=500, detail="服务端未配置 GEMINI_API_KEY，暂不可用语音转文字。")

    data = await audio.read()
    if not data or len(data) < 500:
        raise HTTPException(status_code=400, detail="录音时间太短，未录到有效声音。")
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="单段录音过大（上限 15MB），请分段录制。")

    raw_mime = (audio.content_type or "audio/webm").split(";")[0].strip().lower()
    if raw_mime not in {"audio/webm", "audio/mp4", "audio/mpeg", "audio/wav", "audio/ogg", "audio/x-m4a", "audio/aac"}:
        raw_mime = "audio/webm"
    if raw_mime == "audio/x-m4a":
        raw_mime = "audio/mp4"

    b64_audio = base64.b64encode(data).decode("ascii")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{ASR_MODEL}:generateContent"
    payload = {
        "contents": [
            {
                "parts": [
                    {
                        "text": (
                            "请将这段计算机/人工智能保研面试的口述音频准确转写为纯文字。"
                            "请保留其中的中英文专业术语（如 Transformer、VLM、KV Cache、LoRA、DPO、O(nlogn) 等）并加上自然标点，"
                            "不要添加任何解释、前缀、引号或总结。如果音频中没有清晰人声，请只输出空字符串。"
                        )
                    },
                    {"inline_data": {"mime_type": raw_mime, "data": b64_audio}},
                ]
            }
        ],
        "generationConfig": {"temperature": 0.0},
    }

    try:
        async with httpx.AsyncClient(timeout=45.0) as http_client:
            resp = await http_client.post(url, params={"key": GEMINI_ASR_KEY}, json=payload)
        if resp.status_code != 200:
            raise HTTPException(status_code=502, detail=f"语音识别服务返回异常（HTTP {resp.status_code}）")
        res_json = resp.json()
        candidates = res_json.get("candidates") or []
        parts = (candidates[0].get("content") or {}).get("parts") or [] if candidates else []
        text = "".join(p.get("text", "") for p in parts).strip()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"语音转文字失败：{str(exc)[:120]}")

    if not text:
        raise HTTPException(status_code=400, detail="未识别到清晰人声，请靠近麦克风重试。")

    return {"text": text}


@app.post("/api/interview/next")
async def interview_next(req: InterviewNextRequest, request: Request):
    """无状态代码状态机 + SSE 流式输出面试官提问（仅可见简历 + PPT 要点）。"""
    _require_api_key()
    _check_rate_limit(request)

    step_meta = compute_next_step(req.stage, req.followup_index)
    messages = build_interviewer_messages(req)

    async def event_stream():
        # 先发状态元信息
        yield f"event: meta\ndata: {json.dumps(step_meta, ensure_ascii=False)}\n\n"
        full_q = []
        try:
            stream_kwargs: Dict[str, Any] = {
                "model": INTERVIEWER_MODEL,
                "messages": messages,
                "temperature": 0.5,
                "stream": True,
            }
            if INTERVIEWER_REASONING_EFFORT:
                stream_kwargs["reasoning_effort"] = INTERVIEWER_REASONING_EFFORT
            if EXTRA_BODY:
                stream_kwargs["extra_body"] = EXTRA_BODY
            stream = await client.chat.completions.create(**stream_kwargs)
            async for chunk in stream:
                if chunk.choices and chunk.choices[0].delta and chunk.choices[0].delta.content:
                    delta = chunk.choices[0].delta.content
                    full_q.append(delta)
                    yield f"event: delta\ndata: {json.dumps({'text': delta}, ensure_ascii=False)}\n\n"
            _append_debug_log(
                "interview_next",
                {
                    "stage": req.stage,
                    "followup_index": req.followup_index,
                    "config": req.config.model_dump(),
                    "last_turn": req.history[-1].model_dump() if req.history else None,
                    "generated_question": "".join(full_q),
                },
            )
            yield "event: done\ndata: {}\n\n"
        except Exception as exc:
            yield f"event: error\ndata: {json.dumps({'detail': str(exc)[:200]}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@app.post("/api/diagnose/thread", response_model=ThreadDiagnosisResponse)
async def diagnose_thread(req: DiagnoseThreadRequest, request: Request):
    """单问题串诊断（前端按 5 串并行调用，先返回先渲染）。"""
    _require_api_key()
    _check_rate_limit(request)

    messages = build_thread_diagnosis_messages(req)
    raw = await _call_json_with_retry(messages, ThreadDiagnosisRaw, model=EVALUATOR_MODEL, temperature=0.15)

    # 校验 weak_quotes 是否为精确子串（防模型改写原话）
    all_answers = "\n".join(t.answer for t in req.turns)
    verified_quotes = [q for q in raw.weak_quotes if q and (q in raw.key_answer or q in all_answers)]

    passed_count = sum(1 for c in raw.checklist if c.initial_passed)
    total_count = len(raw.checklist)
    verdict = "passed" if passed_count == total_count else "failed"

    res = ThreadDiagnosisResponse(
        stage=req.stage,
        stage_label=STAGE_SPECS[req.stage]["label"],
        professor_verdict=raw.professor_verdict,
        key_question=raw.key_question,
        key_answer=raw.key_answer,
        weak_quotes=verified_quotes,
        rewrite_direction=raw.rewrite_direction,
        checklist=raw.checklist,
        fact_check=raw.fact_check,
        passed_count=passed_count,
        total_count=total_count,
        verdict=verdict,
        needs_retry=(verdict == "failed"),
    )
    _append_debug_log(
        "diagnose_thread",
        {
            "stage": req.stage,
            "turns": [t.model_dump() for t in req.turns],
            "result": res.model_dump(),
        },
    )
    return res


@app.post("/api/diagnose/summary", response_model=MinefieldSummaryResponse)
async def diagnose_summary(req: DiagnoseSummaryRequest, request: Request):
    """汇总本场 2–3 条高频雷区标签，支持一键带着雷区开启下一轮定向复查。"""
    _require_api_key()
    _check_rate_limit(request)

    messages = build_summary_messages(req.diagnoses)
    return await _call_json_with_retry(messages, MinefieldSummaryResponse, model=INTERVIEWER_MODEL, temperature=0.2)


@app.post("/api/reanswer/grade", response_model=ReanswerGradeResponse)
async def reanswer_grade(req: ReanswerGradeRequest, request: Request):
    """独立重答盲评：剥离旧对话与第一遍回答，保留事实锚点 + 冻结得分点，过关等级由代码计算。"""
    _require_api_key()
    _check_rate_limit(request)

    messages = build_blind_reanswer_messages(req)
    raw = await _call_json_with_retry(messages, ReanswerGradeRaw, model=EVALUATOR_MODEL, temperature=0.1)

    # 对齐冻结 checklist 顺序与 ID，防止模型漏项或乱序
    graded_map = {item.id: item for item in raw.items}
    aligned_items = []
    for fc in req.frozen_checklist:
        if fc.id in graded_map:
            aligned_items.append(graded_map[fc.id])
        else:
            aligned_items.append(
                {
                    "id": fc.id,
                    "passed": False,
                    "reason": "未在作答中体现该得分点",
                }
            )

    from schemas import GradedCriterionItem

    typed_items = [
        i if isinstance(i, GradedCriterionItem) else GradedCriterionItem(**i)
        for i in aligned_items
    ]
    passed_count = sum(1 for i in typed_items if i.passed)
    total_count = len(typed_items)
    verdict = compute_reanswer_verdict(typed_items, req.used_full_hint, raw.fact_integrity_warning)

    res = ReanswerGradeResponse(
        items=typed_items,
        passed_count=passed_count,
        total_count=total_count,
        verdict=verdict,
        used_full_hint=req.used_full_hint,
        fact_integrity_warning=raw.fact_integrity_warning,
        brief_comment=raw.brief_comment,
    )
    _append_debug_log(
        "reanswer_grade",
        {
            "stage": req.stage,
            "key_question": req.key_question,
            "reanswer_text": req.reanswer_text,
            "used_full_hint": req.used_full_hint,
            "result": res.model_dump(),
        },
    )
    return res


# 挂载静态前端
STATIC_DIR = BASE_DIR / "static"
STATIC_DIR.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
async def index():
    return FileResponse(str(STATIC_DIR / "index.html"))
