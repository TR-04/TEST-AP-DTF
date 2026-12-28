from io import BytesIO

import numpy as np
import pytest
from PIL import Image

from dtf.processing import ProcessingError, make_test_sheet, process_image, render_view


def sample_image():
    image = Image.new("RGB", (80, 40), "white")
    for x in range(20, 60):
        for y in range(10, 30):
            image.putpixel((x, y), (220, 30, 40))
    return image


def settings(**overrides):
    data = {
        "widthCm": 5,
        "textileColor": "#FFFFFF",
        "removeBg": False,
        "halftone": {"enabled": False},
        "whiteRetractMm": 0,
    }
    data.update(overrides)
    return data


def test_resize_is_calculated_at_300_dpi():
    result = process_image(sample_image(), settings())

    assert result["width_px"] == 591
    assert result["height_px"] == 296
    assert result["color"].size == (591, 296)


def test_background_removal_preserves_foreground_and_separates_white():
    result = process_image(sample_image(), settings(removeBg=True))

    alpha = np.asarray(result["color"].getchannel("A"))
    assert alpha[0, 0] == 0
    assert alpha[result["height_px"] // 2, result["width_px"] // 2] == 255
    assert result["removed_percent"] > 0
    assert result["coverage_percent"] < 100
    assert result["white_png"].getpixel((0, 0)) == 255


def test_halftone_produces_dots_and_transparency():
    result = process_image(
        sample_image(),
        settings(
            removeBg=True,
            halftone={"enabled": True, "lpi": 30, "minDotMm": 0.2, "minDotAction": "remove"},
        ),
    )

    alpha = np.asarray(result["color"].getchannel("A"))
    assert alpha.min() == 0
    assert alpha.max() == 255
    assert np.count_nonzero(alpha) < alpha.size


def test_white_retraction_reduces_white_channel():
    without_retraction = process_image(sample_image(), settings(removeBg=True, whiteRetractMm=0))
    with_retraction = process_image(sample_image(), settings(removeBg=True, whiteRetractMm=0.5))

    assert np.asarray(with_retraction["white"]).sum() <= np.asarray(without_retraction["white"]).sum()


def test_control_views_and_test_sheet_are_generated():
    result = process_image(sample_image(), settings(removeBg=True))

    for view in ("after", "transparent", "removed", "comparison", "white", "before"):
        assert render_view(result, view).width > 0
    sheet = make_test_sheet(result)
    assert sheet.width >= result["width_px"] * 4
    assert sheet.height >= result["height_px"]


def test_invalid_settings_are_rejected():
    with pytest.raises(ProcessingError):
        process_image(sample_image(), settings(widthCm=0))
    with pytest.raises(ProcessingError):
        process_image(sample_image(), settings(textileColor="blue"))
    with pytest.raises(ProcessingError):
        process_image(sample_image(), settings(halftone={"enabled": True, "lpi": 100}))
