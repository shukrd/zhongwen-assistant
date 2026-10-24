"""Name / voice_id helpers for onboarding."""

from app.onboarding import pick_name, pick_voice_id


def test_pick_name_matches_gender() -> None:
    female = {pick_name("female") for _ in range(40)}
    male = {pick_name("male") for _ in range(40)}
    assert female
    assert male
    # Pools are disjoint in our seed lists
    assert female.isdisjoint(male)


def test_voice_id_by_gender() -> None:
    assert pick_voice_id("female") == "zh-CN-female-1"
    assert pick_voice_id("male") == "zh-CN-male-1"
