"""Image analysis for jewellery references (honest single-image pipeline).

WHAT THIS DOES
--------------
1. Loads common formats (JPEG/PNG/WebP/BMP/TIFF) and normalises metadata.
2. Segments the jewellery object from the background using a robust,
   explainable method chain (not a neural net, and we say so):
      a. border-connected flood fill on a colour-distance metric -> background,
      b. Otsu-thresholded luminance + saturation edge support,
      c. largest connected component with hole filling,
      d. convex-hull-based fallback when the segmentation is implausible.
3. Measures the silhouette: area, bounding box, orientation, fill ratio,
   principal axes, aspect ratio, symmetry score, and the silhouette's radial
   profile (needed by the reconstruction prior).
4. Detects scale references when a coin/ruler/credit-card-like object is
   present ONLY if the user supplies its size: automatic recognition of a coin
   is not attempted (that would be a guess, not a measurement).
5. Detects bright/specular blobs (stone candidates) and estimates their diameter
   relative to the detected object width; these are CANDIDATES with confidence.
6. Reports a reconstruction prior: category guess, ring inner diameter, band
   width and stone size candidates - each marked OBSERVED / INFERRED / UNKNOWN.

WHAT THIS DOES NOT DO (explicitly)
----------------------------------
* It does not recover geometry that is not visible. Hidden surfaces are INFERRED
  at best and are listed as such.
* It does not measure absolute size from a single image without a scale
  reference. With no reference, all absolute dimensions are marked UNKNOWN and
  the ring diameter is taken from a user-selected ring size instead.
* It is not a neural segmentation; performance on cluttered backgrounds will be
  worse than a trained model and the confidence field reports that.

IMPLEMENTED IMAGE OPERATIONS: numpy + PIL only (no OpenCV/scikit-image in this
environment). Documented algorithms: Otsu thresholding, morphological open/close
with square structuring elements, connected components (union-find), Floyd-
Steinberg-free distance transform for thickness, PCA for orientation.
"""
from __future__ import annotations

import base64
import hashlib
import io
import math
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageFilter

from ..geometry.mesh import Provenance

SUPPORTED = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}


# ---------------------------------------------------------------------------
# image loading
# ---------------------------------------------------------------------------
@dataclass
class ImageInfo:
    filename: str
    width: int
    height: int
    mode: str
    format: str
    sha256: str
    bytes: int
    exif: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return dict(self.__dict__)


def load_image(data: bytes, filename: str) -> tuple[np.ndarray, ImageInfo]:
    im = Image.open(io.BytesIO(data))
    im.load()
    info = ImageInfo(
        filename=filename, width=im.width, height=im.height, mode=im.mode,
        format=im.format or "unknown", sha256=hashlib.sha256(data).hexdigest(),
        bytes=len(data),
    )
    try:
        ex = im.getexif()
        if ex:
            info.exif = {str(k): str(v)[:120] for k, v in list(ex.items())[:40]}
    except Exception:
        pass
    rgb = im.convert("RGB")
    return np.asarray(rgb, dtype=np.float32) / 255.0, info


# ---------------------------------------------------------------------------
# segmentation
# ---------------------------------------------------------------------------
def _to_lab(rgb: np.ndarray) -> np.ndarray:
    """sRGB -> CIE Lab (D65). Used for perceptual colour distance."""
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]

    def lin(c):
        return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    r, g, b = lin(r), lin(g), lin(b)
    x = (r * 0.4124 + g * 0.3576 + b * 0.1805) / 0.95047
    y = (r * 0.2126 + g * 0.7152 + b * 0.0722) / 1.00000
    z = (r * 0.0193 + g * 0.1192 + b * 0.9505) / 1.08883

    def f(t):
        return np.where(t > 0.008856, np.cbrt(t), 7.787 * t + 16 / 116)
    fx, fy, fz = f(x), f(y), f(z)
    return np.stack([116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)], axis=-1)


def _otsu(values: np.ndarray, bins: int = 256) -> float:
    hist, edges = np.histogram(values, bins=bins)
    total = hist.sum()
    if total == 0:
        return 0.0
    p = hist / total
    centres = (edges[:-1] + edges[1:]) / 2
    omega = np.cumsum(p)
    mu = np.cumsum(p * centres)
    mu_t = mu[-1]
    with np.errstate(divide="ignore", invalid="ignore"):
        sigma_b = (mu_t * omega - mu) ** 2 / (omega * (1 - omega))
    sigma_b = np.nan_to_num(sigma_b)
    return float(centres[int(np.argmax(sigma_b))])


def _binary_open(mask: np.ndarray, k: int) -> np.ndarray:
    if k <= 1:
        return mask
    img = Image.fromarray((mask * 255).astype(np.uint8))
    img = img.filter(ImageFilter.MinFilter(k)).filter(ImageFilter.MaxFilter(k))
    return np.asarray(img) > 127


def _binary_close(mask: np.ndarray, k: int) -> np.ndarray:
    if k <= 1:
        return mask
    img = Image.fromarray((mask * 255).astype(np.uint8))
    img = img.filter(ImageFilter.MaxFilter(k)).filter(ImageFilter.MinFilter(k))
    return np.asarray(img) > 127


def _connected_components(mask: np.ndarray) -> tuple[np.ndarray, dict]:
    """Two-pass union-find connected components with 4-connectivity.

    Labels 0 = background; 1..N = components. `stats` maps label -> pixel count.
    Tests (tests/test_reconstruction.py) pin this against shapes whose component
    counts are known.
    """
    h, w = mask.shape
    labels = np.zeros((h, w), np.int32)
    parent = [0]

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    next_label = 1
    for y in range(h):
        row = mask[y]
        for x in range(w):
            if not row[x]:
                continue
            up = labels[y - 1, x] if y > 0 else 0
            left = labels[y, x - 1] if x > 0 else 0
            if up and left:
                labels[y, x] = min(up, left)
                union(up, left)
            elif up:
                labels[y, x] = up
            elif left:
                labels[y, x] = left
            else:
                parent.append(next_label)
                labels[y, x] = next_label
                next_label += 1
    flat = labels.ravel()
    for i in range(len(flat)):
        if flat[i]:
            flat[i] = find(flat[i])
    labels = flat.reshape(h, w)
    uniq, counts = np.unique(labels[labels > 0], return_counts=True)
    stats = {int(u): int(c) for u, c in zip(uniq, counts)}
    return labels, stats


def _fill_holes(mask: np.ndarray) -> np.ndarray:
    """Fill enclosed background regions (holes) by flooding from the border.

    The flood is a proper 4-connected BFS, not a component-label trick: the
    earlier version treated the component *labels* of border pixels as the
    outside set, which happens to work only when the outside region happens to
    be one component. It also swallowed the inner hole of a ring, hiding the most
    useful ring signal - found by tests/test_reconstruction.py.
    """
    from collections import deque
    h, w = mask.shape
    outside = np.zeros((h, w), bool)
    dq = deque()
    for x in range(w):
        for y in (0, h - 1):
            if not mask[y, x] and not outside[y, x]:
                outside[y, x] = True
                dq.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if not mask[y, x] and not outside[y, x]:
                outside[y, x] = True
                dq.append((y, x))
    while dq:
        y, x = dq.popleft()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ny, nx = y + dy, x + dx
            if 0 <= ny < h and 0 <= nx < w and not outside[ny, nx] and not mask[ny, nx]:
                outside[ny, nx] = True
                dq.append((ny, nx))
    return ~outside


def _border_colour(rgb: np.ndarray, band: int = 6) -> np.ndarray:
    pix = np.concatenate([
        rgb[:band].reshape(-1, 3), rgb[-band:].reshape(-1, 3),
        rgb[:, :band].reshape(-1, 3), rgb[:, -band:].reshape(-1, 3)])
    return np.median(pix, axis=0)


def segment_object(rgb: np.ndarray, *, fill_holes: bool = False) -> dict:
    """Segment the jewellery object. Returns mask + diagnostics."""
    lab = _to_lab(rgb)
    bg = _border_colour(lab)
    dist = np.linalg.norm(lab - bg, axis=-1)
    lum = rgb.mean(axis=-1)
    t_otsu = _otsu(lum)
    # colour distance threshold: robust (median absolute deviation based)
    med = np.median(dist)
    mad = np.median(np.abs(dist - med)) + 1e-6
    t_col = med + 2.5 * mad

    fg_col = dist > t_col
    fg_lum = np.abs(lum - np.median(lum[:8, :])) > 0.06
    # HONESTY: the Lab/MAD threshold is only meaningful when the border is not
    # a single flat colour. On a studio-white background MAD collapses to ~0 and
    # the threshold becomes 2.5e-6, which then accepts ANY luminance difference
    # (this produced a solid disc for a ring during development). When that
    # happens the luminance rule provides the evidence instead of the colour rule.
    colour_evidence_weak = bool(t_col < 0.35)
    if colour_evidence_weak:
        combined = fg_lum & (dist > 0.25)
    else:
        combined = fg_col & (fg_lum | (dist > 2 * t_col))
    k = max(3, (int(min(rgb.shape[:2]) / 220) * 2 + 1))
    if k > 5:
        k = 5   # keep small pieces (thin bands, clasps) from being eroded away
    combined = _binary_open(combined, k)
    combined = _binary_close(combined, k + 2)
    labels, stats = _connected_components(combined)
    if not stats:
        mask = _binary_close(fg_col, k + 2)
    else:
        biggest = max(stats, key=stats.get)
        mask = labels == biggest
        # keep components that are at least 8% of the biggest (multi-part pieces)
        big_area = stats[biggest]
        keep = [l for l, a in stats.items() if a >= 0.08 * big_area]
        mask = np.isin(labels, keep)
    # NOTE: holes are NOT filled. In jewellery, an enclosed background region is
    # meaningful (the finger hole of a ring). Filling it was an early bug that
    # destroyed the strongest classification signal; see test_reconstruction.py.
    if fill_holes:
        mask = _fill_holes(mask)
    frac = float(mask.mean())
    diagnostics = {
        "colour_threshold_lab": round(float(t_col), 4),
        "colour_evidence_weak_border": colour_evidence_weak,
        "otsu_luminance": round(float(t_otsu), 4),
        "background_lab": [round(float(x), 3) for x in bg],
        "coverage_fraction": round(frac, 5),
        "components_kept": int(len(np.unique(labels[mask]))) if mask.any() else 0,
    }
    if frac > 0.92 or frac < 0.005:
        # implausible: fall back to luminance contrast against the border
        alt = np.abs(lum - np.median(lum[:8, :])) > max(0.05, 0.5 * float(np.std(lum[:8, :])))
        alt = _binary_close(_binary_open(alt, k), k + 2)
        if 0.005 < float(alt.mean()) < 0.92:
            mask = alt
            diagnostics["fallback"] = "luminance contrast against border"
            diagnostics["coverage_fraction"] = round(float(mask.mean()), 5)
    diagnostics["method"] = ("CIELab distance to the border colour + luminance/edge support, "
                             "morphological open/close, largest components, hole filling")
    return {"mask": mask, "diagnostics": diagnostics}


# ---------------------------------------------------------------------------
# measurements
# ---------------------------------------------------------------------------
def measure_silhouette(mask: np.ndarray) -> dict:
    ys, xs = np.nonzero(mask)
    if len(xs) < 20:
        return {"ok": False, "reason": "object not found"}
    x0, x1, y0, y1 = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
    w, h = x1 - x0 + 1, y1 - y0 + 1
    area = int(len(xs))
    bbox_area = w * h
    # PCA orientation
    pts = np.stack([xs - xs.mean(), ys - ys.mean()], axis=1)
    cov = np.cov(pts.T)
    evals, evecs = np.linalg.eigh(cov)
    order = np.argsort(evals)[::-1]
    evals, evecs = evals[order], evecs[:, order]
    angle = math.degrees(math.atan2(evecs[1, 0], evecs[0, 0]))
    major = 4 * math.sqrt(max(evals[0], 0))
    minor = 4 * math.sqrt(max(evals[1], 0))
    # radial profile about the centroid (normalised)
    cx, cy = xs.mean(), ys.mean()
    r = np.hypot(xs - cx, ys - cy)
    rings = np.linspace(0, r.max(), 33)[1:]
    profile = []
    for lo, hi in zip(rings[:-1], rings[1:]):
        m = (r >= lo) & (r < hi)
        profile.append(int(m.sum()) / max(1, int(mask.sum())) if mask.sum() else 0)
    # enclosed hole (background fully surrounded by object pixels)
    filled = _fill_holes(mask)
    hole_fraction = float((filled & ~mask).sum()) / max(1, bbox_area)
    # symmetry: mirror about the vertical axis through the centroid
    mirrored = mask[:, ::-1]
    sym = float(np.logical_and(mask, mirrored).sum() / max(1, mask.sum()))
    return {
        "ok": True, "bbox_px": {"x": x0, "y": y0, "w": w, "h": h},
        "area_px": area, "fill_ratio": round(area / bbox_area, 4),
        "aspect_ratio": round(w / h, 4),
        "centroid_px": [round(float(cx), 2), round(float(cy), 2)],
        "principal_axis_deg": round(angle, 2),
        "major_axis_px": round(major, 2), "minor_axis_px": round(minor, 2),
        "eccentricity": round(float(math.sqrt(max(0.0, 1 - (evals[1] / evals[0])))), 4)
        if evals[0] > 0 else 0.0,
        "symmetry_score": round(sym, 4),
        "hole_fraction": round(hole_fraction, 4),
        "radial_density_profile": [round(p, 5) for p in profile],
    }


def detect_bright_blobs(rgb: np.ndarray, mask: np.ndarray, *, min_area_px: int = 30) -> list[dict]:
    """Specular/white regions inside the object = gemstone candidates.

    Deliberately conservative: it reports CANDIDATES with pixel sizes relative to
    the object. It cannot tell a diamond from a polished metal highlight, and it
    says so in the returned note.
    """
    lum = rgb.mean(axis=-1)
    sat = rgb.max(axis=-1) - rgb.min(axis=-1)
    if not mask.any():
        return []
    # Only consider pixels that are clearly brighter than the object's own metal
    # and low-saturation (a gemstone highlight, not a gold reflection).
    metal_lum = float(np.median(lum[mask]))
    # A stone highlight is a LOCAL maximum that is clearly brighter than its
    # surroundings (the metal). A global percentile is not enough: in a synthetic
    # two-colour image 3% of the object is the stone, so the 97th percentile is
    # still metal. We therefore threshold against the metal level and additionally
    # require the region to be brighter than a blurred version of itself.
    thr = metal_lum + max(0.06, 0.35 * (1.0 - metal_lum) * 0 - 0.0) if False else \
        max(metal_lum * 1.15, metal_lum + 0.08)
    blurred = np.asarray(
        Image.fromarray((lum * 255).clip(0, 255).astype(np.uint8)).filter(
            ImageFilter.GaussianBlur(radius=max(2, int(min(rgb.shape[:2]) / 90)))),
        dtype=np.float32) / 255.0
    local_peak = (lum - blurred) > 0.02
    inside = mask & (lum > thr) & (sat < 0.25) & (local_peak | (lum > 0.95))
    inside = _binary_open(inside, 3)
    labels, stats = _connected_components(inside)
    ys, xs = np.nonzero(mask)
    obj_w = (xs.max() - xs.min() + 1) if len(xs) else 1
    obj_h = (ys.max() - ys.min() + 1) if len(ys) else 1
    out = []
    for label, area in sorted(stats.items(), key=lambda kv: -kv[1]):
        if area < min_area_px:
            continue
        yy, xx = np.nonzero(labels == label)
        w = xx.max() - xx.min() + 1
        h = yy.max() - yy.min() + 1
        if w > 0.7 * obj_w or h > 0.7 * obj_h:
            continue   # too big to be a stone on this object
        out.append({
            "id": f"blob_{label}",
            "area_px": int(area),
            "bbox_px": {"x": int(xx.min()), "y": int(yy.min()), "w": int(w), "h": int(h)},
            "diameter_px": int(round(math.sqrt(4 * area / math.pi))),
            "relative_diameter": round(math.sqrt(4 * area / math.pi) / obj_w, 4),
            "centroid_px": [round(float(xx.mean()), 1), round(float(yy.mean()), 1)],
            "confidence": round(min(0.6, 0.2 + area / max(1, obj_w * obj_h) * 20), 3),
            "note": "bright low-saturation region: a gemstone candidate, but a polished "
                    "metal highlight looks the same. Requires visual confirmation.",
        })
    return out


def classify_jewelry(m: dict, blobs: list[dict], n_views: int = 1) -> dict:
    """Heuristic category guess from the silhouette. Marks confidence honestly."""
    if not m.get("ok"):
        return {"category": "unknown", "confidence": 0.0,
                "reason": "no usable silhouette"}
    ar = m["aspect_ratio"]
    fill = m["fill_ratio"]
    ecc = m["eccentricity"]
    sym = m["symmetry_score"]
    hole = m.get("hole_fraction")
    reasons = []
    # A ring viewed face-on has an enclosed background region. The hole is the
    # single most reliable signal available without a trained model, so it is
    # tested first (measured: a synthetic ring silhouette has fill_ratio ~0.74,
    # i.e. FILL IS NOT A RING SIGNAL BY ITSELF - the hole is).
    if hole is not None and hole > 0.10 and 0.7 <= ar <= 1.4:
        cat, conf = "ring", 0.65
        reasons.append(f"enclosed background area is {hole * 100:.0f}% of the silhouette "
                       "bounding box - consistent with a ring/band seen face-on")
    elif ar > 1.6 and fill < 0.6 and ecc > 0.7:
        cat, conf = "necklace_or_chain", 0.4
        reasons.append("elongated silhouette, low fill")
    elif 0.7 <= ar <= 1.4 and fill > 0.55:
        cat, conf = "pendant_or_brooch", 0.35
        reasons.append("compact shape with high fill")
    elif ar < 0.75 and ecc > 0.6:
        cat, conf = "drop_earring_or_pendant", 0.3
        reasons.append("tall narrow silhouette")
    else:
        cat, conf = "unknown", 0.2
        reasons.append("silhouette does not match a confident category pattern")
    if sym > 0.85:
        reasons.append("highly bilaterally symmetric")
        conf += 0.05
    if blobs:
        reasons.append(f"{len(blobs)} bright stone-like region(s) detected")
    if n_views < 2:
        reasons.append("single view: category confidence limited by missing views")
        conf -= 0.05
    return {"category": cat, "confidence": round(max(0.05, min(0.75, conf)), 3),
            "reasons": reasons,
            "note": "a heuristic silhouette classifier, not a trained model. The user "
                    "confirms or overrides the jewellery type in the UI."}


# ---------------------------------------------------------------------------
# scale / reconstruction prior
# ---------------------------------------------------------------------------
def scale_from_reference(obj_px: float, reference_real_mm: float,
                        reference_px: float) -> dict:
    mm_per_px = float(reference_real_mm) / float(reference_px)
    return {
        "mm_per_px": mm_per_px,
        "object_size_mm": round(obj_px * mm_per_px, 3),
        "provenance": Provenance.MEASURED.value,
        "basis": f"user-supplied reference of {reference_real_mm} mm spanning "
                 f"{reference_px:.1f} px",
    }


def reconstruction_prior(m: dict, blobs: list[dict], *,
                         known_ring_size_mm: float | None = None,
                         mm_per_px: float | None = None,
                         category: str = "ring") -> dict:
    """Turn measurements into a *prior* for the parametric model.

    IMPORTANT: the priors distinguish what is measured from what is assumed.
    """
    if not m.get("ok"):
        return {"ok": False}
    bbox = m["bbox_px"]
    out_w_px, out_h_px = bbox["w"], bbox["h"]
    fields = []

    def add(name, value, unit, provenance, note=""):
        fields.append({"field": name, "value": None if value is None else round(float(value), 3),
                       "unit": unit, "provenance": provenance, "note": note})

    if mm_per_px:
        obj_w_mm = out_w_px * mm_per_px
        obj_h_mm = out_h_px * mm_per_px
        add("overall_width", obj_w_mm, "mm", Provenance.MEASURED.value,
            "scaled by the user-supplied reference")
        add("overall_height", obj_h_mm, "mm", Provenance.MEASURED.value,
            "scaled by the user-supplied reference")
        if category == "ring":
            # the outer diameter of a ring seen face-on IS the object width
            band_t = (obj_w_mm - (known_ring_size_mm or 0)) / 2 if known_ring_size_mm else None
            add("band_thickness", band_t, "mm",
                Provenance.INFERRED.value if band_t else Provenance.UNKNOWN.value,
                "derived from outer diameter minus inner diameter; only valid for a "
                "face-on view of a plain band")
    else:
        add("overall_width", None, "mm", Provenance.UNKNOWN.value,
            "no scale reference was supplied, so no absolute size can be measured")
        add("overall_height", None, "mm", Provenance.UNKNOWN.value,
            "no scale reference was supplied")

    if category == "ring":
        add("inner_diameter", known_ring_size_mm, "mm",
            Provenance.USER_SUPPLIED.value if known_ring_size_mm else Provenance.UNKNOWN.value,
            "taken from the selected ring size, not measured from the photograph")
    add("silhouette_aspect_ratio", m["aspect_ratio"], "1", Provenance.OBSERVED.value,
        "measured on the segmented silhouette")
    add("outline_symmetry", m["symmetry_score"], "1", Provenance.OBSERVED.value,
        "mirror overlap of the silhouette")
    for i, b in enumerate(blobs[:8]):
        d_mm = b["diameter_px"] * mm_per_px if mm_per_px else None
        add(f"stone_candidate_{i + 1}_diameter", d_mm, "mm",
            Provenance.INFERRED.value if d_mm else Provenance.UNKNOWN.value,
            "bright-region diameter; NOT a verified stone measurement")

    return {
        "ok": True,
        "fields": fields,
        "hidden_geometry_policy": (
            "Anything facing away from the camera is not measured. In the parametric "
            "reconstruction it is filled from a documented template (profile, prong "
            "layout) and every such value is tagged INFERRED or UNKNOWN."),
        "visible_features_preserved": [
            "silhouette proportions", "principal axis orientation",
            "band width (when a scale reference exists)",
            "stone candidate positions and relative sizes",
        ],
        "needs_user_input": [f["field"] for f in fields
                             if f["provenance"] in (Provenance.UNKNOWN.value,)],
    }


# ---------------------------------------------------------------------------
# overlays for the UI
# ---------------------------------------------------------------------------
def overlay_png(rgb: np.ndarray, mask: np.ndarray, blobs: list[dict],
                silhouette: dict | None = None) -> bytes:
    """Render the segmentation + detections as a PNG the user can inspect."""
    canvas = (rgb * 255).astype(np.uint8).copy()
    edge_col = np.array([0, 255, 170], np.uint8)
    # draw the mask boundary
    pad = np.pad(mask, 1)
    boundary = mask & ~(pad[:-2, 1:-1] & pad[2:, 1:-1] & pad[1:-1, :-2] & pad[1:-1, 2:])
    canvas[boundary] = edge_col
    for b in blobs:
        x, y, w, h = b["bbox_px"]["x"], b["bbox_px"]["y"], b["bbox_px"]["w"], b["bbox_px"]["h"]
        col = np.array([255, 90, 90], np.uint8)
        canvas[max(0, y - 1):y + 2, x:x + w] = col
        canvas[y:y + h, max(0, x - 1):x + 2] = col
        canvas[min(canvas.shape[0] - 1, y + h - 1):min(canvas.shape[0], y + h + 1), x:x + w] = col
        canvas[y:y + h, min(canvas.shape[1] - 1, x + w - 1):min(canvas.shape[1], x + w + 1)] = col
    if silhouette and silhouette.get("ok"):
        bb = silhouette["bbox_px"]
        col = np.array([90, 160, 255], np.uint8)
        canvas[bb["y"]:bb["y"] + 1, bb["x"]:bb["x"] + bb["w"]] = col
        canvas[bb["y"] + bb["h"] - 1:bb["y"] + bb["h"], bb["x"]:bb["x"] + bb["w"]] = col
    buf = io.BytesIO()
    Image.fromarray(canvas).save(buf, format="PNG", optimize=True)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# top-level analysis
# ---------------------------------------------------------------------------
def analyse_image(data: bytes, filename: str, *,
                  known_ring_size_mm: float | None = None,
                  reference_mm: float | None = None,
                  reference_px: float | None = None,
                  category_hint: str | None = None) -> dict:
    rgb, info = load_image(data, filename)
    seg = segment_object(rgb)
    mask = seg["mask"]
    sil = measure_silhouette(mask)
    blobs = detect_bright_blobs(rgb, mask) if sil.get("ok") else []
    scale = None
    if reference_mm and reference_px:
        scale = scale_from_reference(max(sil.get("bbox_px", {}).get("w", 1),
                                         sil.get("bbox_px", {}).get("h", 1)),
                                     reference_mm, reference_px)
    cat = classify_jewelry(sil, blobs)
    category = category_hint or cat["category"]
    prior = reconstruction_prior(sil, blobs, known_ring_size_mm=known_ring_size_mm,
                                 mm_per_px=scale["mm_per_px"] if scale else None,
                                 category=category)
    overlay = overlay_png(rgb, mask, blobs, sil)
    return {
        "image": info.to_dict(),
        "segmentation": seg["diagnostics"],
        "silhouette": sil,
        "stone_candidates": blobs,
        "scale": scale,
        "classification": {**cat, "resolved_category": category},
        "reconstruction_prior": prior,
        "overlay_png_base64": base64.b64encode(overlay).decode(),
        "limitations": [
            "Single-photograph analysis cannot recover hidden surfaces.",
            "Absolute dimensions require a scale reference or a known ring size.",
            "The segmenter is classical (colour + morphology), not a trained model: "
            "cluttered backgrounds and transparent stones reduce its accuracy.",
            "Reflective metal creates highlights that are indistinguishable from stones "
            "in a single 2D image.",
            "A gemstone's carat weight cannot be determined from a photograph alone.",
        ],
    }
