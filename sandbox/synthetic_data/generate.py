"""TZ-Sandbox: synthetic comment-data generator.

Produces data that LOOKS like what this project collects from Telegram
(ChannelUserName/PostId/CommentId/CommentDate/CommentText/SenderId/Country)
but is entirely fabricated: template phrases combined with a seeded random
number generator, fake channel names, fake numeric sender ids. No real
channel names, usernames, or scraped text appear anywhere in this file or
its output - safe to run, inspect, and publish.

This exists so the rest of the Stage 1 "sandbox"/demo material
(sandbox/demo_pipeline/, sandbox/tutorials/) has something to run against
without needing a live Telegram session or real collected data, per
checklist ТЗ "Demo runnable on synthetic/aggregated data".
"""
from __future__ import annotations

import random
from dataclasses import dataclass, asdict

# Deliberately generic/fake - do not replace with real channel names.
FAKE_CHANNELS = ["demo_newsfeed", "demo_community", "demo_discussion"]

_UK_TEMPLATES = [
    "Привіт, як справи? Дуже дякую за відповідь!",
    "Це дуже цікава новина, дякую що поділились.",
    "Коли буде наступне оновлення?",
    "Повністю згоден з попереднім коментарем.",
    "Дякую, дуже корисна інформація.",
    "Хто ще це бачив? Поділіться думками.",
]
_RU_TEMPLATES = [
    "Привет, как дела? Спасибо за ответ!",
    "Очень интересная новость, спасибо что поделились.",
    "Когда будет следующее обновление?",
    "Полностью согласен с предыдущим комментарием.",
    "Спасибо, очень полезная информация.",
    "Кто ещё это видел? Поделитесь мнением.",
]
_EN_TEMPLATES = [
    "Hello, thanks for the update!",
    "This is a very interesting piece of news, thanks for sharing.",
    "When is the next update coming?",
    "I completely agree with the previous comment.",
    "Thanks, that was very useful information.",
    "Has anyone else seen this? Share your thoughts.",
]
_MEDIA_ONLY = ["", "", ""]  # represents a sticker/photo/voice with no caption

_ALL_TEMPLATES = (
    [(t, "uk") for t in _UK_TEMPLATES]
    + [(t, "ru") for t in _RU_TEMPLATES]
    + [(t, "en") for t in _EN_TEMPLATES]
    + [(t, "unknown") for t in _MEDIA_ONLY]
)


@dataclass
class SyntheticComment:
    ChannelUserName: str
    PostId: int
    CommentId: int
    CommentDate: str
    CommentText: str
    SenderId: int
    Country: str
    expected_language: str  # ground truth for this synthetic row - NOT a real field


def generate_synthetic_comments(n: int, seed: int = 42) -> list[SyntheticComment]:
    """Deterministic (seeded) - the same seed always produces the same
    dataset, which matters for a reproducible demo/tutorial."""
    rng = random.Random(seed)
    rows = []
    comment_id = 1
    for _ in range(n):
        channel = rng.choice(FAKE_CHANNELS)
        post_id = rng.randint(1, 50)
        text, expected_language = rng.choice(_ALL_TEMPLATES)
        sender_id = rng.randint(100000, 999999)
        country = rng.choice(["UK", "RU"])
        day = rng.randint(1, 28)
        hour = rng.randint(0, 23)
        minute = rng.randint(0, 59)
        comment_date = f"2026-01-{day:02d}T{hour:02d}:{minute:02d}:00+00:00"
        rows.append(SyntheticComment(
            ChannelUserName=channel,
            PostId=post_id,
            CommentId=comment_id,
            CommentDate=comment_date,
            CommentText=text,
            SenderId=sender_id,
            Country=country,
            expected_language=expected_language,
        ))
        comment_id += 1
    return rows


def generate_synthetic_comment_dicts(n: int, seed: int = 42) -> list[dict]:
    return [asdict(c) for c in generate_synthetic_comments(n, seed)]


if __name__ == "__main__":
    import json
    import sys

    n = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    for row in generate_synthetic_comment_dicts(n):
        print(json.dumps(row, ensure_ascii=False))
