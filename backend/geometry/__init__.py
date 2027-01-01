"""WoodNest canonical geometry ingestion and curve primitives."""

from backend.geometry.curves import (
    build_normalized_part,
    flatten_curve_loop,
    flatten_curve_loops_to_polygon,
    flatten_curve_segment,
    signed_area,
    transform_curve_loops,
    transform_point,
)

__all__ = [
    "build_normalized_part",
    "flatten_curve_loop",
    "flatten_curve_loops_to_polygon",
    "flatten_curve_segment",
    "signed_area",
    "transform_curve_loops",
    "transform_point",
]
