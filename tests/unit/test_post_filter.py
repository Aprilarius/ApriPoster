from __future__ import annotations

from datetime import UTC, datetime, timedelta

from apriposter.services.post_filter import evaluate_vk_post


def _now() -> datetime:
    return datetime(2026, 12, 13, 18, 0, tzinfo=UTC)


def _ts(hours_ago: float = 1.0) -> int:
    return int((_now() - timedelta(hours=hours_ago)).timestamp())


def test_accepts_text_only_and_cleans_vk_artifacts() -> None:
    post = {
        "id": 101,
        "date": _ts(1),
        "text": "Привет [club123|Дизайн Клуб]!\n\n#ui@my_group\n\n\nПодписывайся на наш паблик!",
        "attachments": [],
    }
    res = evaluate_vk_post(
        post,
        {"tail_cut_phrases": ["Подписывайся на"], "strip_vk_mentions": True},
        now=_now(),
    )
    assert res.accepted is True
    assert res.photo_urls == []
    assert res.cleaned_text == "Привет Дизайн Клуб!\n\n#ui"


def test_accepts_photo_only_and_picks_max_resolution() -> None:
    post = {
        "id": 102,
        "date": _ts(2),
        "text": "",
        "attachments": [
            {
                "type": "photo",
                "photo": {
                    "sizes": [
                        {"type": "s", "width": 75, "height": 75, "url": "https://vk.com/s.jpg"},
                        {"type": "z", "width": 1280, "height": 720, "url": "https://vk.com/z.jpg"},
                    ]
                },
            }
        ],
    }
    res = evaluate_vk_post(post, now=_now())
    assert res.accepted is True
    assert res.cleaned_text == ""
    assert res.photo_urls == ["https://vk.com/z.jpg"]


def test_skips_repost_ad_pinned_and_old_posts() -> None:
    repost = {"id": 1, "date": _ts(1), "text": "ok", "copy_history": [{"id": 99}]}
    assert evaluate_vk_post(repost, now=_now()).skip_reason == "repost"

    ad = {"id": 2, "date": _ts(1), "text": "buy", "marked_as_ads": 1}
    assert evaluate_vk_post(ad, now=_now()).skip_reason == "ad"

    pinned = {"id": 3, "date": _ts(1), "text": "pin", "is_pinned": 1}
    assert evaluate_vk_post(pinned, {"skip_pinned": True}, now=_now()).skip_reason == "pinned"

    old = {"id": 4, "date": _ts(48), "text": "old"}
    assert evaluate_vk_post(old, max_age_hours=24, now=_now()).skip_reason == "too_old"


def test_skips_unsupported_attachments() -> None:
    for att_type in ("video", "audio", "poll", "doc", "article", "clip"):
        post = {
            "id": 200,
            "date": _ts(1),
            "text": "Смотрите",
            "attachments": [
                {"type": "photo", "photo": {"sizes": [{"type": "x", "url": "https://vk.com/a.jpg"}]}},
                {"type": att_type, att_type: {}},
            ],
        }
        res = evaluate_vk_post(post, now=_now())
        assert res.accepted is False
        assert res.skip_reason == f"unsupported_attachment:{att_type}"


def test_skips_stop_words_and_external_links() -> None:
    post = {"id": 300, "date": _ts(1), "text": "Лучшее казино тут https://spam.example"}
    res1 = evaluate_vk_post(post, {"stop_words": ["Казино"]}, now=_now())
    assert res1.skip_reason == "stop_word"

    res2 = evaluate_vk_post(post, {"skip_external_links": True}, now=_now())
    assert res2.skip_reason == "external_link"


def test_replace_rules_literal_and_regex() -> None:
    post = {
        "id": 400,
        "date": _ts(1),
        "text": "Реклама. Скидки на vk.com/old_group только сегодня!",
        "attachments": [],
    }
    res = evaluate_vk_post(
        post,
        {
            "replace_rules": [
                {"find": "re:Реклама\\.\\s*", "replace": ""},
                {"find": "vk.com/old_group", "replace": "t.me/new_channel"},
            ]
        },
        now=_now(),
    )
    assert res.accepted is True
    assert res.cleaned_text == "Скидки на t.me/new_channel только сегодня!"


def test_content_hash_ignores_whitespace_and_query_params() -> None:
    from apriposter.services.post_filter import compute_content_hash

    h1 = compute_content_hash("Привет   мир!", ["https://sun9.userapi.com/abc.jpg?size=1"])
    h2 = compute_content_hash("привет мир!", ["https://sun9.userapi.com/abc.jpg?size=2"])
    assert h1 == h2
