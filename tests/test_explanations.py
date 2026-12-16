"""Every explanation has its own fixed plain-words sentence, so a failure the adapter classifies can always be shown."""

import pytest

from trellis_studio.explanations import Explanation, explanation_text


@pytest.mark.parametrize("explanation", list(Explanation))
def test_an_explanation_has_a_fixed_sentence(explanation: Explanation) -> None:
    text = explanation_text(explanation)

    assert text.endswith(".")
    assert text.strip()


def test_no_two_explanations_share_a_sentence() -> None:
    texts = [explanation_text(explanation) for explanation in Explanation]

    assert len(set(texts)) == len(texts)
