import pytest

from ai_service.similarity import cosine_similarity


@pytest.mark.parametrize(
    ("left", "right", "expected"),
    [
        ([1, 2, 3], [1, 2, 3], 1),
        ([1, 0], [0, 1], 0),
        ([1, 0], [-1, 0], -1),
        ([1, 1], [2, 0], 2**-0.5),
        ([1e308, 1e308], [1e308, 1e308], 1),
        ([1e-300, 1e-300], [1e-300, 1e-300], 1),
        ((3, 4), (6, 8), 1),
    ],
)
def test_cosine(left, right, expected):
    score = cosine_similarity(left, right)
    assert score == pytest.approx(expected)
    assert -1 <= score <= 1
    assert score == pytest.approx(cosine_similarity(right, left))


@pytest.mark.parametrize(
    "invalid",
    [
        [],
        [0, 0],
        [float("nan"), 1],
        [float("inf"), 1],
        [float("-inf"), 1],
        ["1", 0],
        [True, 0],
        [None, 0],
        [complex(1, 2), 0],
        None,
        "10",
        [10**1000, 1],
    ],
)
def test_invalid_vectors(invalid):
    with pytest.raises(ValueError):
        cosine_similarity(invalid, [1, 0])
    with pytest.raises(ValueError):
        cosine_similarity([1, 0], invalid)


def test_invalid_dimensions():
    with pytest.raises(ValueError, match="dimensions"):
        cosine_similarity([1, 2], [1, 2, 3])
