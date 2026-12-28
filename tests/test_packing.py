import pytest

from dtf.packing import LayoutError, VisualInfo, compute_layout, mm_to_px


def make_visual(visual_id, width, height):
    return VisualInfo(id=visual_id, name=visual_id, width_px=width, height_px=height)


def test_layout_preserves_dimensions_and_copies():
    visuals = [make_visual("a", 40, 20), make_visual("b", 30, 30)]
    layout = compute_layout(
        visuals,
        {"a": 2, "b": 1},
        width_cm=2,
        spacing_mm=0,
        margin_mm=0,
        allow_rotation=False,
    )

    assert layout.width_px == mm_to_px(20)
    assert len(layout.placements) == 3
    assert [placement.copy_index for placement in layout.placements] == [1, 2, 1]
    assert all(placement.width_px > 0 and placement.height_px > 0 for placement in layout.placements)


def test_rotation_is_used_when_original_does_not_fit():
    visual = make_visual("large", 100, 40)
    with pytest.raises(LayoutError):
        compute_layout([visual], {"large": 1}, width_cm=0.6, spacing_mm=0, margin_mm=0, allow_rotation=False)

    layout = compute_layout([visual], {"large": 1}, width_cm=0.6, spacing_mm=0, margin_mm=0, allow_rotation=True)
    assert layout.placements[0].rotated is True
    assert layout.placements[0].width_px == 40
    assert layout.placements[0].height_px == 100


def test_copy_limit_is_enforced():
    visual = make_visual("a", 10, 10)
    with pytest.raises(LayoutError):
        compute_layout([visual], {"a": 201}, width_cm=2, spacing_mm=0, margin_mm=0, allow_rotation=False)


def test_megapixel_limit_is_enforced():
    visual = make_visual("a", 1, 1000)
    with pytest.raises(LayoutError):
        compute_layout([visual], {"a": 1}, width_cm=1000, spacing_mm=0, margin_mm=0, allow_rotation=False)
