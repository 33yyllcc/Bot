"""الحسابات المجانية: واحد يكمّل الثاني، وكل عطل إله تصرف مفهوم. خادم وهمي محلي بدل الشركات."""

import time

import pytest
from aiohttp import web

from bot import ai
from bot.config import config
from bot.providers import PROVIDERS, Provider


@pytest.fixture
async def world_ai(monkeypatch, data_dir):
    """say[الحساب] = قائمة أجوبة (رقم، جسم، ترويسة). اللي ما بي شي يجاوب باسمه."""
    say: dict[str, list] = {}
    seen: list[tuple[str, dict]] = []

    async def reply(request):
        code, body = request.match_info["code"], await request.json()
        seen.append((code, body))
        assert request.headers["Authorization"] == f"Bearer key-{code}"
        number, data, headers = say[code].pop(0) if say.get(code) else (200, answer(code), {})
        return web.json_response(data, status=number, headers=headers)

    app = web.Application(client_max_size=50_000_000)
    app.router.add_post("/{code}/chat/completions", reply)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = runner.addresses[0][1]
    for code, real in list(PROVIDERS.items()):
        fields = {name: getattr(real, name) for name in Provider.__dataclass_fields__}
        monkeypatch.setitem(PROVIDERS, code, Provider(**fields | {"url": f"http://127.0.0.1:{port}/{code}/"}))
    for code in ("groq", "openrouter"):
        monkeypatch.setitem(config.ai_keys, code, f"key-{code}")
    ai._rest.clear()
    yield say, seen
    await ai.close()
    await runner.cleanup()


def answer(text) -> dict:
    return {"choices": [{"message": {"content": text}}]}


def models(seen) -> list[str]:
    return [body.get("model") or code for code, body in seen]


async def test_one_covers_for_the_other(world_ai):
    say, seen = world_ai
    assert await ai.answer("سؤال") == "groq"
    say["groq"] = [(429, {"error": {"message": "requests per day"}}, {"retry-after": "7200"}),
                   (429, {"error": {"message": "tokens per minute"}}, {"retry-after": "3.5"})]
    assert await ai.answer("سؤال") == "openrouter"
    assert await ai.answer("سؤال") == "openrouter"  # Groq مرتاح، ما ينسأل
    assert models(seen) == ["qwen/qwen3.8-27b", "qwen/qwen3.8-27b", "openai/gpt-oss-120b", "openrouter", "openrouter"]
    assert ["✅" in line for line in ai.status()] == [False, True]


async def test_all_used_up_for_the_day(world_ai):
    say, _ = world_ai
    say["groq"] = [(429, {}, {"retry-after": "40000"})] * 2
    say["openrouter"] = [(429, {"error": {"message": "Rate limit exceeded: free-models-per-day"}}, {})]
    with pytest.raises(ai.AIError, match="باچر") as caught:
        await ai.answer("سؤال")
    assert "bait settings" in caught.value.alert
    assert all("خلصت حصته" in line for line in ai.status())


async def test_busy_is_not_the_end_of_the_day(world_ai):
    say, _ = world_ai
    say["groq"], say["openrouter"] = [(503, {}, {})] * 2, [(200, {"error": {"code": 502, "message": "x"}}, {})]
    with pytest.raises(ai.AIError, match="بعد دقيقة") as caught:
        await ai.answer("سؤال")
    assert not caught.value.alert


async def test_dead_keys(world_ai):
    say, _ = world_ai
    say["groq"], say["openrouter"] = [(401, {}, {})] * 2, [(402, {}, {})]
    with pytest.raises(ai.AIError, match="واگع") as caught:
        await ai.answer("سؤال")
    assert "المفتاح" in caught.value.alert and all("❌" in line for line in ai.status())


@pytest.mark.parametrize("odd", [answer(""), answer(None), {}, {"choices": []}, [], answer("<think>أفكر</think>")])
async def test_an_empty_answer_goes_to_the_next(world_ai, odd):
    say, _ = world_ai
    say["groq"] = [(200, odd, {})] * 2
    assert await ai.answer("سؤال") == "openrouter"


async def test_thoughts_are_not_shown(world_ai):
    world_ai[0]["groq"] = [(200, answer("<thought>\nخل أحسب\n</thought>هلا\nالجواب 5"), {})]
    assert await ai.answer("سؤال") == "هلا\nالجواب 5"


async def test_too_big_for_one_is_not_a_fault(world_ai):
    say, seen = world_ai
    say["openrouter"] = [(413, {}, {})]
    say["groq"] = [(200, answer('{"questions": [{"q": "س؟", "options": ["أ", "ب"], "answer": 1}]}'), {})]
    assert (await ai.read_questions("ورقة"))[0]["right"] == 1
    assert [code for code, _ in seen] == ["openrouter", "groq"] and not ai._rest
    assert seen[0][1]["max_tokens"] > seen[1][1]["max_tokens"] == 4500  # حصة Groq بالدقيقة 8000


async def test_old_answers_are_cut_and_pictures_skip_the_blind(world_ai):
    from test_adding import picture
    say, seen = world_ai
    await ai.answer("بعد", history=[{"role": "assistant", "content": "ا" * 5000}])
    assert len(seen[0][1]["messages"][1]["content"]) == ai.MEMORY_ROOM
    say["groq"] = [(503, {}, {})]
    assert await ai.answer("", picture()) == "openrouter"
    assert "openai/gpt-oss-120b" not in models(seen)


async def test_a_broken_picture_is_explained(world_ai):
    with pytest.raises(ai.AIError, match="ما تنفتح"):
        await ai.answer("", b"not a picture")


def test_when_the_quota_comes_back():
    assert ai._wait("12", "") == 13
    assert ai._wait("", "slow down") == 60
    assert 0 < ai._wait("", "free-models-per-day") <= 86_460
    assert time.time() + ai._wait("", "per day") > time.time()
