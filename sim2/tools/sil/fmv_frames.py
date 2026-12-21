"""Identify FMV frames from the current simulator log, in decoder output order."""

import re
from pathlib import Path

_FRAME = re.compile(r"FMV Writing .*[/\\](fmv_(?:\d+_)?\d+\.bmp)\b")
_VIDEO = re.compile(r"Written .*video_(\d+)\.(png|bmp)")


def frames_and_recent(log_path, window=12):
    frames = []
    recent = {}
    for line in Path(log_path).read_text(errors="replace").splitlines():
        frame = _FRAME.search(line)
        if frame:
            frames.append(frame[1])
        video = _VIDEO.search(line)
        if video:
            recent[int(video[1])] = (frames[-window:], video[2])
    return frames, recent
