"""Export browser replay assets from the matching T-JEPA experiments."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
MEDIA = ROOT / "static/media/gallery"
REPLAY = MEDIA / "replays"
PREVIEWS = MEDIA / "previews"
REGIONS = ("O", "Z", "F", "LpWM")
VISUAL = ("lewm", "fork_jepa")
COLUMNS = 10


def read_json(path):
    return json.loads(path.read_text())


def checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(condition, message):
    if not condition:
        raise ValueError(message)


def pixel_replay(raw, record, atlas_path):
    goal = raw["lewm_goal"]
    height, width, _ = goal.shape
    frames = [goal]
    models = []
    for key in VISUAL:
        run = record["models"][key]
        images = raw[f"{key}_frames"]
        steps = int(run["executed_steps"])
        success = bool(raw[f"{key}_success"].item())
        check(
            images.dtype == np.uint8
            and images.shape == (steps + 1, height, width, 3)
            and np.array_equal(raw[f"{key}_steps"], np.arange(steps + 1))
            and len(raw[f"{key}_actions"]) == steps
            and np.array_equal(images[0], raw[f"{key}_root"])
            and np.array_equal(images[0], raw["lewm_root"])
            and np.array_equal(raw[f"{key}_goal"], goal)
            and success == run["actual_success"],
            f"{atlas_path}: inconsistent {key} recording",
        )
        models.append(dict(key=key, steps=steps, success=success, offset=len(frames)))
        frames.extend(images)
    columns = min(COLUMNS, len(frames))
    rows = (len(frames) + columns - 1) // columns
    atlas = Image.new("RGB", (width * columns, height * rows))
    for index, frame in enumerate(frames):
        atlas.paste(Image.fromarray(frame), (index % columns * width, index // columns * height))
    atlas_path.parent.mkdir(parents=True, exist_ok=True)
    atlas.save(atlas_path, lossless=True)
    with Image.open(atlas_path) as exported:
        check(np.array_equal(np.asarray(exported), np.asarray(atlas)), f"{atlas_path}: pixel mismatch")
    return dict(atlas=atlas_path.relative_to(ROOT).as_posix(), tile=[width, height, columns], models=models)


def region_replay(raw, goal, records, prefix=""):
    models = []
    start = raw[f"{prefix}O_positions"][0]
    for key in REGIONS:
        positions = raw[f"{prefix}{key}_positions"]
        actions = raw[f"{prefix}{key}_actions"].reshape(-1, 2)
        run = records[key]
        steps = run["physical_steps"]
        distance = np.linalg.norm(positions[-1] - goal)
        check(
            positions.shape == (steps + 1, 2)
            and len(actions) == steps
            and np.isfinite(positions).all()
            and np.array_equal(positions[0], start)
            and np.isclose(distance, run["final_distance"], atol=1e-10, rtol=0)
            and bool(distance <= 0.05) == run["success"],
            f"{prefix}{key}: inconsistent region replay",
        )
        models.append(dict(key=key, steps=steps, success=run["success"], positions=positions.tolist()))
    return dict(goal=np.asarray(goal).tolist(), models=models)


def overview_replay(source):
    directory = source / "visualizations/task_examples/action_map"
    episode_id = read_json(directory / "provenance.json")["selected_ids"][1]
    records = {}
    for key in REGIONS:
        report = source / f"visualizations/regions/horizon/action_map/{key}/seed_0/h10/result.json"
        run = next(entry for entry in read_json(report)["episodes"] if entry["episode_id"] == episode_id)
        records[key] = dict(run, physical_steps=sum(map(len, run["executed_actions"])))
    goal = records["O"]["goal"]
    check(all(run["goal"] == goal for run in records.values()), "Overview: model goals differ")
    with np.load(directory / "selected_trajectories.npz", allow_pickle=False) as raw:
        for key in REGIONS:
            check(
                np.array_equal(raw[f"episode_{episode_id}_{key}_actions"], records[key]["executed_actions"]),
                f"Overview: {key} actions differ from the execution log",
            )
        return region_replay(raw, goal, records, f"episode_{episode_id}_")


def region_replay_from_logs(source, episode_id):
    sys.path.insert(0, str(source.resolve()))
    from tj.piecewise import PiecewiseDynamics

    raw, records = {}, {}
    for key in REGIONS:
        report = source / f"visualizations/regions/horizon/action_map/{key}/seed_0/h10/result.json"
        run = next(entry for entry in read_json(report)["episodes"] if entry["episode_id"] == episode_id)
        actions = np.asarray(run["executed_actions"]).reshape(-1, 2)
        dynamics = PiecewiseDynamics("action_map_partition")
        dynamics.restore(np.asarray(run["start"]))
        positions = [dynamics.snapshot()]
        for action in actions:
            dynamics.step(action)
            positions.append(dynamics.snapshot())
        check(np.allclose(positions[-1], run["final_position"], atol=1e-10, rtol=0),
              f"Episode {episode_id}, {key}: terminal position differs from the log")
        raw[f"{key}_positions"] = np.asarray(positions)
        raw[f"{key}_actions"] = actions
        records[key] = dict(run, physical_steps=len(actions))
    goal = records["O"]["goal"]
    check(all(run["goal"] == goal and run["success"] for run in records.values()),
          f"Episode {episode_id}: expected a shared goal and success for all four models")
    return region_replay(raw, goal, records)


def save_preview(replay, file):
    target = PREVIEWS / Path(file).with_suffix(".webp")
    target.parent.mkdir(parents=True, exist_ok=True)
    if "atlas" in replay:
        width, height, columns = replay["tile"]
        start_index = replay["models"][0]["offset"]
        start_x, start_y = start_index % columns * width, start_index // columns * height
        image = Image.new("RGB", (256, 128), "#d4dee7")
        with Image.open(ROOT / replay["atlas"]) as atlas:
            for box, x in [((start_x, start_y, start_x + width, start_y + height), 0),
                           ((0, 0, width, height), 129)]:
                image.paste(atlas.crop(box).resize((127, 128), Image.Resampling.LANCZOS), (x, 0))
    else:
        image = Image.new("RGB", (256, 128), "#eef3f7")
        draw = ImageDraw.Draw(image)
        left, top, span = 71, 7, 114
        draw.rectangle((left, top, left + span, top + span), fill="#fff", outline="#c7d4df")
        for x0, y0, x1, y1 in [(0.5, 0, 0.5, 1), (0, 0.5, 1, 0.5)]:
            draw.line((left + x0 * span, top + y0 * span, left + x1 * span, top + y1 * span), fill="#d7e0e8")
        sx, sy = replay["models"][0]["positions"][0]
        gx, gy = replay["goal"]
        sx, sy = left + sx * span, top + (1 - sy) * span
        gx, gy = left + gx * span, top + (1 - gy) * span
        draw.ellipse((gx - 6, gy - 6, gx + 6, gy + 6), outline="#007b65", width=2)
        draw.line((gx - 3, gy, gx + 3, gy), fill="#007b65", width=2)
        draw.line((gx, gy - 3, gx, gy + 3), fill="#007b65", width=2)
        draw.ellipse((sx - 4, sy - 4, sx + 4, sy + 4), fill="#354658", outline="#fff")
    image.save(target, lossless=True)
    return target.relative_to(ROOT).as_posix()


def export(source):
    replays = {}
    for scene in read_json(MEDIA / "manifest.json")["files"]:
        original = source / scene["source"]
        check(checksum(original) == scene["sha256"], f"{original}: GIF does not match the gallery")
        if scene["file"] == "regions/action_map_planning.gif":
            replay = overview_replay(source)
        else:
            record = read_json(original.with_suffix(".json"))
            raw_path = original.with_suffix(".npz")
            check(record["gif_sha256"] == scene["sha256"], f"{original}: mismatched result")
            check(checksum(raw_path) == record["raw_sha256"], f"{raw_path}: mismatched recording")
            with np.load(raw_path, allow_pickle=False) as raw:
                if scene["task"] == "regions":
                    replay = region_replay(raw, raw["goal"], record["models"])
                else:
                    atlas = REPLAY / Path(scene["file"]).with_suffix(".webp")
                    replay = pixel_replay(raw, record, atlas)
        replay["preview"] = save_preview(replay, scene["file"])
        replays[scene["file"]] = replay

    file = "regions/replay_119"
    replay = region_replay_from_logs(source, 119)
    replay["preview"] = save_preview(replay, file)
    replays[file] = replay

    output = ROOT / "static/js/gallery-replay-data.js"
    output.write_text("window.forkGalleryReplays = {\n" + ",\n".join(
        f"  {json.dumps(file)}: {json.dumps(replay, separators=(',', ':'), allow_nan=False)}"
        for file, replay in replays.items()
    ) + "\n};\n")
    print(f"Exported {len(replays)} verified replays.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiment_root", type=Path)
    export(parser.parse_args().experiment_root)
