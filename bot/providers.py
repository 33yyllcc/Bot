"""حسابات الذكاء اللي البوت يعرف يشتغل عليها. كلها بنفس شكل الطلب، فإضافة واحد جديد سطرين هنا."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Model:
    body: dict
    sees: bool = False
    think: int = 0  # رموز زايدة للموديل اللي يفكر قبل ما يجاوب


@dataclass(frozen=True)
class Provider:
    name: str
    prefix: str
    page: str
    url: str
    check: str
    models: tuple[Model, ...]
    pictures: int  # أكثر عدد صور بالطلب الواحد
    room: int  # أطول جواب تسمح بي الحصة


PROVIDERS = {
    "groq": Provider(
        "Groq", "gsk_", "console.groq.com/keys", "https://api.groq.com/openai/v1/", "models",
        (Model({"model": "qwen/qwen3.8-27b", "reasoning_effort": "none"}, sees=True),
         Model({"model": "openai/gpt-oss-120b", "reasoning_effort": "low"}, think=800)), pictures=1, room=4500),
    "openrouter": Provider(
        "OpenRouter", "sk-or-", "openrouter.ai/settings/keys", "https://openrouter.ai/api/v1/", "key",
        # آخر واحد بالقائمة يختار أي موديل مجاني متوفر، فإذا انسحب موديل البوت يبقى يشتغل
        (Model({"models": ["google/gemma-4-31b-it:free", "nvidia/nemotron-3.5-super-vl:free", "openrouter/free"],
                "reasoning": {"effort": "low", "exclude": True}}, sees=True, think=2000),), pictures=4, room=12_000),
    "mistral": Provider(
        "Mistral", "", "console.mistral.ai/api-keys", "https://api.mistral.ai/v1/", "models",
        (Model({"model": "mistral-small-latest"}, sees=True),), pictures=4, room=8000),
}
