from solution import lookup


def test_generation_change_invalidates_the_cached_value():
    assert lookup("user", 1) == "user:1"
    assert lookup("user", 2) == "user:2"
    assert lookup("other", 1) == "other:1"
