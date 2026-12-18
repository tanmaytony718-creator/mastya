import os, cv2, numpy as np

_model = None
def _yolo():
    global _model
    p = os.environ.get("WASTE_MODEL", os.path.join(os.path.dirname(__file__), "models", "waste.pt"))
    if _model is None:
        _model = False
        if os.path.exists(p):
            try:
                from ultralytics import YOLO
                _model = YOLO(p)
            except Exception:
                pass
    return _model or None

def _load(path):
    img = cv2.imread(path)
    if img is None:
        raise ValueError("Could not read image")
    h, w = img.shape[:2]
    return cv2.resize(img, (640, max(1, int(640 * h / w))))

def coverage(path):
    """Return (fraction of frame covered by waste 0-1, item count, engine)."""
    img = _load(path)
    m = _yolo()
    if m:
        boxes = m(img, conf=0.25, verbose=False)[0].boxes.xyxy.int().tolist()
        mask = np.zeros(img.shape[:2], np.uint8)
        for x1, y1, x2, y2 in boxes:
            mask[max(y1, 0):y2, max(x1, 0):x2] = 1
        return float(mask.mean()), len(boxes), "yolo"
    # Fallback heuristic: cluttered, high-texture regions approximate debris.
    g = cv2.GaussianBlur(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    e = cv2.dilate(cv2.Canny(g, 60, 150), np.ones((7, 7), np.uint8))
    e = cv2.morphologyEx(e, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    n, _, st, _ = cv2.connectedComponentsWithStats(e)
    items = int(sum(1 for i in range(1, n) if st[i, cv2.CC_STAT_AREA] > 600))
    return float((e > 0).mean()), items, "opencv-heuristic"

def same_scene(a, b, min_matches=15):
    """ORB feature match: do before/after photos show the same drain segment?"""
    orb = cv2.ORB_create(1000)
    ga, gb = (cv2.cvtColor(_load(p), cv2.COLOR_BGR2GRAY) for p in (a, b))
    _, da = orb.detectAndCompute(ga, None)
    _, db = orb.detectAndCompute(gb, None)
    if da is None or db is None:
        return False
    ms = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True).match(da, db)
    return sum(1 for m in ms if m.distance < 50) >= min_matches
