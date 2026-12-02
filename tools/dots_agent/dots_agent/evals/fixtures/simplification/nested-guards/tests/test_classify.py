from solution import classify


def test_classify_keeps_the_same_labels():
    assert classify(None) == "missing"
    assert classify(-2) == "neg"
    assert classify(0) == "zero"
    assert classify(3) == "pos"
