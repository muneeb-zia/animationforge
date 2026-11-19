"""The 3D island's geography: the facts the film shows have to be where the record puts them."""

from __future__ import annotations

import numpy as np

from forge_blender_runtime import isleplan as ip


def test_the_box_of_ropes_is_thirty_three_metres_above_the_sea():
    box = ip.anchors()["box"]
    assert abs(box[2] - ip.BOX_HEIGHT) < 1.0 and abs(float(ip.isle_z(box[0], box[1])) - box[2]) < 0.1  # on the ground, not floating


def test_the_lighthouse_gate_and_door_stand_on_the_top_and_the_landing_is_at_the_cliff_edge():
    a = ip.anchors()
    for name in ("tower", "gate", "door", "middle"):
        assert a[name][2] > ip.TOP - 2, name
    west = a["west"]
    step = np.array([np.cos(ip.WEST), np.sin(ip.WEST)]) * 6.0
    assert west[2] > ip.TOP - 3 and float(ip.isle_z(west[0] + step[0], west[1] + step[1])) < west[2] - 15  # six metres on, a sheer drop


def test_the_landing_stairs_run_from_the_water_to_the_top_cut_into_the_gully():
    line = np.array(ip.stairs_line())
    assert line[0, 2] < 3 and line[-1, 2] > ip.TOP - 3 and (np.diff(line[:, 2]) >= 0).all()
    run = np.hypot(np.diff(line[:, 0]), np.diff(line[:, 1]))
    steepest = np.degrees(np.arctan2(np.diff(line[:, 2]), run)).max()
    assert steepest < 60  # a stair a man can climb
    ground = ip.isle_z(line[:, 0], line[:, 1])
    assert np.abs(np.maximum(ground, 1.6) - line[:, 2]).max() < 2.5  # on the rock, neither buried nor floating


def test_the_path_runs_from_the_gate_to_the_west_landing_over_the_top():
    pts = np.array(ip.path_points())
    assert np.allclose(pts[-1], ip.anchors()["west"][:2])
    assert (ip.isle_z(pts[:, 0], pts[:, 1]) > ip.TOP - 3).all()


def test_the_sea_surrounds_it():
    th = np.linspace(-np.pi, np.pi, 72)
    assert (ip.isle_z(np.cos(th) * ip.A * 1.25, np.sin(th) * ip.B * 1.25) < 0).all()
