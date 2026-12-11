"""Post-processing for Gildwings video renders: loop check, square crop, frame rate, encode. ffmpeg only, no GPU."""
import json
import subprocess


def run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"{cmd[0]} failed: {p.stderr[-800:]}")
    return p.stdout


def probe(path):
    out = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames",
               "-show_entries", "stream=width,height,nb_read_frames,r_frame_rate", "-of", "json", path])
    s = json.loads(out)["streams"][0]
    num, den = s["r_frame_rate"].split("/")
    return {"width": int(s["width"]), "height": int(s["height"]),
            "frames": int(s["nb_read_frames"]), "fps": float(num) / float(den)}


def _gray_frame(path, index, size=64):
    """One frame as raw 8-bit grayscale, scaled to size x size."""
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", path, "-vf", f"select=eq(n\\,{index}),scale={size}:{size},format=gray",
         "-vframes", "1", "-f", "rawvideo", "-"], capture_output=True).stdout
    if len(raw) != size * size:
        raise RuntimeError(f"could not read frame {index} of {path}")
    return raw


def loop_difference(path):
    """Mean absolute difference between the first and last frame, 0 (identical) to 255. Small means the clip loops cleanly."""
    n = probe(path)["frames"]
    a, b = _gray_frame(path, 0), _gray_frame(path, n - 1)
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


def finish(src, dst, square=None, fps=None, fmt="mp4"):
    """Crop to a centred square of `square` px (optional), change frame rate by motion interpolation (optional),
    drop audio, and encode as mp4 (H.264) or webm (VP9)."""
    filters = []
    if fps:
        filters.append(f"minterpolate=fps={fps}:mi_mode=mci")
    if square:
        filters.append("crop='min(iw,ih)':'min(iw,ih)'")
        filters.append(f"scale={square}:{square}:flags=lanczos")
    filters.append("format=yuv420p")
    codec = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-movflags", "+faststart"] if fmt == "mp4" \
        else ["-c:v", "libvpx-vp9", "-b:v", "0", "-crf", "32", "-row-mt", "1"]
    run(["ffmpeg", "-v", "error", "-y", "-i", src, "-an", "-vf", ",".join(filters), *codec, dst])
    return dst
