def test_slugify_strips_punctuation():
    assert slugify("Hello, World!") == "hello-world"


def test_slugify_collapses_whitespace():
    assert slugify("a   b") == "a-b"


@pytest.mark.parametrize("cents,expected", [(0, "$0.00"), (1999, "$19.99")])
def test_format_money(cents, expected):
    assert format_money(cents) == expected
