"""Matched-frame measurements in native 1080p display coordinates."""
import cv2
import numpy as np

# Vertices trace the visible interior of the original slot in four Reaction poses.
GAP_POLYGONS = {
    240: [(560, 993), (760, 950), (1000, 884), (1170, 850), (1290, 878),
          (1370, 915), (1350, 941), (1170, 971), (860, 995), (630, 1007)],
    251: [(568, 988), (810, 935), (1050, 887), (1300, 835), (1342, 876),
          (1323, 907), (1200, 938), (950, 972), (685, 998)],
    270: [(395, 945), (610, 924), (870, 904), (1135, 869), (1265, 875),
          (1330, 915), (1230, 950), (1000, 968), (660, 968), (430, 955)],
    288: [(464, 1001), (715, 955), (960, 906), (1185, 855), (1250, 863),
          (1310, 906), (1265, 948), (1075, 968), (840, 994), (600, 1016)],
}
# These strips follow the torn cuff lip beside PLAY in two independently sampled poses.
EDGE_POLYGONS = {
    214: [(758, 392), (828, 377), (902, 388), (974, 431), (1030, 498),
          (1066, 590), (1091, 715), (1072, 850), (1016, 916), (990, 887),
          (1030, 784), (1031, 664), (1006, 565), (954, 482), (876, 431), (783, 424)],
    219: [(886, 341), (984, 329), (1061, 360), (1130, 421), (1181, 506),
          (1216, 639), (1215, 771), (1173, 922), (1100, 966), (1092, 924),
          (1143, 832), (1158, 706), (1146, 586), (1106, 494), (1040, 425), (958, 385), (893, 380)],
}
WALL_FRAME = 251
WALL_BOX = (1580, 788, 1750, 1015)
GAP_LUMA_MAX = 56.0


def luma(rgb):
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)


def polygon_mask(shape, points):
    canvas = np.zeros(shape, dtype=np.uint8)
    cv2.fillPoly(canvas, [np.array(points, dtype=np.int32)], 1)
    return canvas.astype(bool)


def dark_gap_pixels(rgb, frame):
    gray = luma(rgb)
    mask = polygon_mask(gray.shape, GAP_POLYGONS[frame])
    return int(np.count_nonzero(gray[mask] <= GAP_LUMA_MAX))


def edge_raggedness(rgb, frame):
    gray = luma(rgb)
    fine = cv2.GaussianBlur(gray, (0, 0), .62)
    broad = cv2.GaussianBlur(gray, (0, 0), 2.7)
    mask = polygon_mask(gray.shape, EDGE_POLYGONS[frame])
    # High-frequency contrast as a fraction of the local edge contrast.
    residual = np.abs(fine - broad)
    dx = cv2.Sobel(broad, cv2.CV_32F, 1, 0, ksize=3, scale=.125)
    dy = cv2.Sobel(broad, cv2.CV_32F, 0, 1, ksize=3, scale=.125)
    return float(residual[mask].mean() / max(1e-6, np.hypot(dx, dy)[mask].mean()))


def flat_wall_noise(rgb, box=WALL_BOX):
    x0, y0, x1, y1 = box
    gray = luma(rgb[y0:y1, x0:x1])
    smooth = cv2.GaussianBlur(gray, (0, 0), 3.5)
    residual = (gray - smooth)[11:-11, 11:-11]
    return float(np.sqrt(np.mean(residual ** 2)))
