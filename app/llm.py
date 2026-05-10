import httpx

from app.config import get_settings
from app.retrieval import SearchResult


SYSTEM_PROMPT = """你是企业内部知识库问答助手。
请严格根据提供的资料片段回答问题。
如果资料中没有明确依据，请回答“当前资料中未找到明确依据”。
回答要清晰、分点，涉及流程、日期、金额、职责时不要编造。
请在答案中用 [1]、[2] 这样的编号标注依据。"""


def build_context(results: list[SearchResult]) -> str:
    blocks: list[str] = []
    for index, result in enumerate(results, start=1):
        location = result.source
        if result.page:
            location += f" 第{result.page}页"
        if result.section:
            location += f" {result.section}"
        blocks.append(f"[{index}] 来源：{location}\n{result.text}")
    return "\n\n".join(blocks)


async def answer_question(question: str, results: list[SearchResult]) -> tuple[str, bool]:
    settings = get_settings()
    if not settings.llm_api_key:
        return _fallback_answer(question, results), False

    base_url = settings.llm_base_url.rstrip("/")
    url = f"{base_url}/v1/chat/completions"
    payload = _build_payload(question, results, settings, stream=False)
    headers = {"Authorization": f"Bearer {settings.llm_api_key}", "Content-Type": "application/json"}
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(url, json=payload, headers=headers)
        response.raise_for_status()
        data = response.json()
    return data["choices"][0]["message"]["content"].strip(), True


async def answer_question_stream(question: str, results: list[SearchResult]):
    """Yield content chunks from streaming LLM response."""
    settings = get_settings()
    if not settings.llm_api_key:
        yield _fallback_answer(question, results)
        return

    base_url = settings.llm_base_url.rstrip("/")
    url = f"{base_url}/v1/chat/completions"
    payload = _build_payload(question, results, settings, stream=True)
    headers = {"Authorization": f"Bearer {settings.llm_api_key}", "Content-Type": "application/json"}
    async with httpx.AsyncClient(timeout=120) as client:
        async with client.stream("POST", url, json=payload, headers=headers) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if line.startswith("data: "):
                    data_str = line[6:]
                    if data_str == "[DONE]":
                        break
                    import json
                    try:
                        chunk = json.loads(data_str)
                        delta = chunk.get("choices", [{}])[0].get("delta", {})
                        content = delta.get("content", "")
                        if content:
                            yield content
                    except Exception:
                        continue


def _build_payload(question: str, results: list[SearchResult], settings, stream: bool) -> dict:
    context = build_context(results)
    user_prompt = f"""问题：{question}

资料片段：
{context}

请基于资料片段回答。"""
    return {
        "model": settings.llm_model,
        "temperature": settings.llm_temperature,
        "stream": stream,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
    }


def _fallback_answer(question: str, results: list[SearchResult]) -> str:
    if not results:
        return "当前资料中未找到明确依据。"
    lines = [
        "已检索到相关资料，但当前未配置大模型 API Key，因此先返回可参考的原文片段：",
        f"问题：{question}",
        "",
    ]
    for index, result in enumerate(results, start=1):
        location = result.source
        if result.page:
            location += f" 第{result.page}页"
        if result.section:
            location += f" {result.section}"
        snippet = result.text[:450].replace("\n", " ")
        lines.append(f"[{index}] {location}，相关度 {result.score:.3f}")
        lines.append(snippet)
        lines.append("")
    lines.append("填写 .env 中的 LLM_API_KEY 后，系统会基于这些资料自动生成正式回答。")
    return "\n".join(lines).strip()
