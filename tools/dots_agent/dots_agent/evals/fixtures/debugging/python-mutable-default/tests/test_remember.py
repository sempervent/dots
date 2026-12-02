from solution import remember


def test_calls_do_not_share_a_list():
    first = remember("a")
    second = remember("b")
    assert first == ["a"]
    assert second == ["b"]
