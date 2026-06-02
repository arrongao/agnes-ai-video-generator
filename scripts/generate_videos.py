"""Step 3: Generate video clips from scene images using Agnes video API."""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from api_client import create_video_task, poll_video_task, extract_video_urls, download_url


def generate_scene_videos(script_path: str, output_dir: str | None = None,
                          num_frames: int = 81, frame_rate: float = 24,
                          width: int = 1152, height: int = 768,
                          seed: int | None = None, timeout: int = 900,
                          interval: int = 10, raw: bool = False) -> dict:
    with open(script_path, "r", encoding="utf-8") as f:
        script = json.load(f)

    if output_dir is None:
        output_dir = os.path.dirname(script_path) or "."

    vid_dir = os.path.join(output_dir, "videos")
    os.makedirs(vid_dir, exist_ok=True)

    scenes = script.get("scenes", [])
    results = []

    for scene in scenes:
        scene_num = scene.get("scene", 0)
        visual_prompt = scene.get("visual_prompt", "")
        image_url = scene.get("image_url")
        image_path = scene.get("image_path")

        # Resume support: skip if video file already exists on disk
        vid_filename = f"scene_{scene_num:02d}.mp4"
        vid_path_expected = os.path.join(vid_dir, vid_filename)
        if os.path.isfile(vid_path_expected):
            print(f"  Skipping scene {scene_num}: video already exists at {vid_path_expected}", file=sys.stderr)
            scene["video_path"] = vid_path_expected
            results.append({"scene": scene_num, "success": True, "skipped": True})
            continue

        # For video generation, enhance prompt with animation instructions
        camera_motion = scene.get("camera_motion", "gentle camera movement")
        video_prompt = (
            f"{visual_prompt}, {camera_motion}, smooth animation, "
            f"cinematic motion, high quality video"
        )

        # Use image_url if available (image-to-video gives better results)
        input_image = image_url if image_url else None

        print(f"  Creating video task for scene {scene_num}...", file=sys.stderr)
        print(f"    Mode: {'image-to-video' if input_image else 'text-to-video'}", file=sys.stderr)
        print(f"    Frames: {num_frames}, FPS: {frame_rate}", file=sys.stderr)

        try:
            # Create task
            task_data = create_video_task(
                prompt=video_prompt,
                image_url=input_image,
                width=width,
                height=height,
                num_frames=num_frames,
                frame_rate=frame_rate,
                seed=seed,
            )

            task_id = task_data.get("id")
            if not task_id:
                print(f"    Error: No task ID returned", file=sys.stderr)
                results.append({"scene": scene_num, "success": False, "error": "No task ID"})
                continue

            print(f"    Task ID: {task_id}, polling...", file=sys.stderr)

            # Poll for completion
            final = poll_video_task(str(task_id), timeout=timeout, interval=interval)
            status = str(final.get("status", "")).lower()

            if status == "completed":
                urls = extract_video_urls(final)
                if urls:
                    video_url = urls[0]
                    vid_filename = f"scene_{scene_num:02d}.mp4"
                    vid_path = os.path.join(vid_dir, vid_filename)
                    print(f"    Downloading video from {video_url[:80]}...", file=sys.stderr)
                    local_path = download_url(video_url, vid_path)

                    scene["video_url"] = video_url
                    scene["video_path"] = local_path
                    print(f"    Saved: {local_path}", file=sys.stderr)
                    results.append({"scene": scene_num, "success": True})
                else:
                    print(f"    Warning: Completed but no video URL", file=sys.stderr)
                    results.append({"scene": scene_num, "success": False, "error": "No video URL"})
            else:
                print(f"    Task failed with status: {status}", file=sys.stderr)
                results.append({"scene": scene_num, "success": False, "error": f"status={status}"})

        except Exception as exc:
            print(f"    Error: {exc}", file=sys.stderr)
            results.append({"scene": scene_num, "success": False, "error": str(exc)})

    # Update script file
    script["scenes"] = scenes
    with open(script_path, "w", encoding="utf-8") as f:
        json.dump(script, f, ensure_ascii=False, indent=2)

    return {
        "script_path": script_path,
        "video_dir": vid_dir,
        "total": len(scenes),
        "success": sum(1 for r in results if r["success"]),
        "results": results if raw else None,
    }


def main():
    parser = argparse.ArgumentParser(description="Generate video clips from scene images.")
    parser.add_argument("--script", required=True, help="Path to script.json")
    parser.add_argument("--output-dir", default=None, help="Output directory")
    parser.add_argument("--num-frames", type=int, default=81, help="Frames per video (8n+1, max 441)")
    parser.add_argument("--frame-rate", type=float, default=24, help="Frame rate (1-60)")
    parser.add_argument("--width", type=int, default=1152, help="Video width")
    parser.add_argument("--height", type=int, default=768, help="Video height")
    parser.add_argument("--seed", type=int, default=None, help="Random seed for reproducibility")
    parser.add_argument("--timeout", type=int, default=900, help="Polling timeout (seconds)")
    parser.add_argument("--interval", type=int, default=10, help="Polling interval (seconds)")
    parser.add_argument("--raw", action="store_true", help="Include raw API responses")
    args = parser.parse_args()

    # Validate num_frames
    if args.num_frames > 441 or (args.num_frames - 1) % 8 != 0:
        print("Error: --num-frames must satisfy 8n+1 and be <= 441 (e.g., 81, 121, 241)", file=sys.stderr)
        sys.exit(1)

    print(f"Generating videos from script: {args.script}", file=sys.stderr)

    result = generate_scene_videos(
        args.script, args.output_dir, args.num_frames, args.frame_rate,
        args.width, args.height, args.seed, args.timeout, args.interval, args.raw
    )

    print(f"\nDone: {result['success']}/{result['total']} videos generated", file=sys.stderr)
    print(f"Videos saved to: {result['video_dir']}", file=sys.stderr)

    print(json.dumps({
        "output_dir": result["video_dir"],
        "total": result["total"],
        "success": result["success"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
