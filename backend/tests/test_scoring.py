import pytest

from app.agent.scoring import combined_score


def test_without_critique_visual_metrics_fill_the_scale():
    s = combined_score(ssim=0.9, pixel_score=0.6)
    assert s.weights == pytest.approx({"ssim": 2 / 3, "pixel": 1 / 3}, abs=1e-4)
    assert s.score == pytest.approx(0.8, abs=1e-3)


def test_with_critique_uses_plan_weights():
    s = combined_score(ssim=1.0, pixel_score=1.0, critique=0.5)
    assert s.weights == {"ssim": 0.4, "pixel": 0.2, "critique": 0.4}
    assert s.score == pytest.approx(0.8)


def test_identical_images_score_one():
    assert combined_score(ssim=1.0, pixel_score=1.0).score == 1.0
