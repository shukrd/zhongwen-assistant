"""voice_id helpers for onboarding."""

from app.onboarding import pick_voice_id


def test_voice_id_by_gender() -> None:
    assert pick_voice_id("female") == "zh-CN-female-1"
    assert pick_voice_id("male") == "zh-CN-male-1"
