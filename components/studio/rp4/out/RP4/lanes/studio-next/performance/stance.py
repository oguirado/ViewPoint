"""Evaluate independently labeled video frames against the reopened geometry."""
import math

SCHEMA = "sn-c-perf.stance/v1"


class StanceRefusal(ValueError):
    pass


def require(ok, reason):
    if not ok:
        raise StanceRefusal(reason)


def audit(annotation, movie_sha256, scene):
    require(annotation["schema"] == SCHEMA and annotation["video_sha256"] == movie_sha256,
            "stance_annotation_movie_mismatch")
    require(annotation["index_origin"] == 0 and annotation["frame_count"] == 288,
            "stance_annotation_clock_mismatch")
    require(set(annotation["feet"]) == {"L", "R"}, "stance_annotation_coverage")
    series = scene["evaluated_soles_by_frame"]
    summary = {}
    for side, intervals in annotation["feet"].items():
        require([row["index"] for row in series[side]] == list(range(288)), "sole_geometry_frame_roster")
        cursor = planted = 0
        error = slide = 0.0
        minimum_area = math.inf
        previous = None
        for interval in intervals:
            start, end, label = (interval[key] for key in ("first_index", "last_index", "label"))
            require(type(start) is int and type(end) is int and start == cursor and start <= end < 288,
                    "stance_annotation_coverage")
            require(label in {"stance", "swing"} and label != previous, "stance_annotation_unresolved")
            cursor, previous = end+1, label
            if label == "swing":
                continue
            anchor = series[side][start]["position_xy_m"]
            for row in series[side][start:cursor]:
                planted += 1
                error = max(error, row["floor_error_m"])
                slide = max(slide, math.dist(anchor, row["position_xy_m"]))
                minimum_area = min(minimum_area, row["contact_area_m2"])
        require(cursor == 288 and 0 < planted < 288, "stance_annotation_coverage")
        require(error <= .010 and slide <= .010, "independent_stance_error_over_1cm")
        require(minimum_area > .015, "independent_stance_support_too_small")
        summary[side] = {"stance_frames": planted, "max_floor_error_m": error,
                         "max_slide_m": slide, "min_support_area_m2": minimum_area}
    return summary


def controls(movie_sha256, scene):
    """A declared extra stance must be examined even when the author called it swing."""
    feet = {}
    for side, stances in scene["stances_1_based"].items():
        cursor = 0
        feet[side] = []
        for beginning, end in stances:
            start = beginning-1
            if cursor < start:
                feet[side].append({"first_index": cursor, "last_index": start-1, "label": "swing"})
            feet[side].append({"first_index": start, "last_index": end-1, "label": "stance"})
            cursor = end
    annotation = {"schema": SCHEMA, "video_sha256": movie_sha256,
                  "index_origin": 0, "frame_count": 288, "feet": feet}
    audit(annotation, movie_sha256, scene)
    feet["L"][0]["last_index"] = 11
    feet["L"][1]["first_index"] = 12
    observed = []
    for sha, expected in ((movie_sha256, "independent_stance_error_over_1cm"),
                          ("0"*64, "stance_annotation_movie_mismatch")):
        try:
            audit(annotation, sha, scene)
        except StanceRefusal as error:
            if str(error) == expected:
                observed.append(expected)
                continue
            raise RuntimeError("independent_stance_control_wrong_rejection") from error
        raise RuntimeError("independent_stance_control_unexpected_pass")
    return observed
