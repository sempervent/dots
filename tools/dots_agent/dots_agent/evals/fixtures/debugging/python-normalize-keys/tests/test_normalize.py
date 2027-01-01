from solution import normalize


def test_keys_are_folded_and_the_last_value_wins():
    rows = [
        {" Name ": "ada"},
        {"name": "grace"},
        {"NAME": "kay"},
    ]
    assert normalize(rows) == {"name": "kay"}
