from solution import label


def test_label_preserves_behavior():
    assert label(True, 1) == "on:1"
    assert label(False, 2) == "off:2"
