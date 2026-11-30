"""Shared fixtures. Synthetic images are generated with known ground truth so that the
vision code can be *measured* against truth instead of eyeballed."""
import numpy as np
import cv2
import pytest


@pytest.fixture(scope="session")
def ring_image(tmp_path_factory):
    """A face-on gold ring: bore diameter 320 px, band 50 px, stone r=26 at (350,155)."""
    img = np.full((700, 700, 3), 245, np.uint8)
    cv2.circle(img, (350, 350), 210, (60, 160, 220), -1)     # gold band (BGR)
    cv2.circle(img, (350, 350), 160, (245, 245, 245), -1)    # bore
    cv2.circle(img, (350, 155), 26, (230, 230, 235), -1)     # stone
    p = tmp_path_factory.mktemp("imgs") / "ring_gold.png"
    cv2.imwrite(str(p), img)
    return p


@pytest.fixture(scope="session")
def rose_image(tmp_path_factory):
    img = np.full((700, 700, 3), 245, np.uint8)
    cv2.circle(img, (350, 350), 210, (120, 140, 225), -1)
    cv2.circle(img, (350, 350), 160, (245, 245, 245), -1)
    p = tmp_path_factory.mktemp("imgs") / "ring_rose.png"
    cv2.imwrite(str(p), img)
    return p
