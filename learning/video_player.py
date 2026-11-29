"""Two reading modes for existing constant-frame-rate project videos."""

import math


def player(video, language, frame_rate=5):
    """Preserve native video markup and add progressively enhanced frame controls."""
    if not math.isfinite(frame_rate) or frame_rate <= 0:
        raise ValueError("A positive demonstration frame rate is required")
    en = language == "en"
    playback = "Full video" if en else "整段播放"
    frames = "Frame by frame" if en else "逐帧查看"
    previous = "Previous frame" if en else "上一帧"
    following = "Next frame" if en else "下一帧"
    position = "Video frame (zero-based)" if en else "视频帧（从 0 开始）"
    loading = "Loading frame information…" if en else "正在读取视频帧信息…"
    note = "Video frames start at 0. Experiment step labels appear in the image." if en else "视频帧从 0 开始，实验步编号见画面。"
    return f"""<div class="project-video-player" data-video-frame-rate="{frame_rate:g}">
{video}
<div class="project-video-controls" hidden>
  <div class="project-video-modes" role="group" aria-label="{'Viewing mode' if en else '观看方式'}">
    <button type="button" data-video-mode="playback" aria-pressed="true">{playback}</button>
    <button type="button" data-video-mode="frames" aria-pressed="false">{frames}</button>
  </div>
  <div class="project-frame-controls" hidden>
    <div class="project-frame-actions">
      <button type="button" data-video-frame-step="-1" disabled>{previous}</button>
      <button type="button" data-video-frame-step="1" disabled>{following}</button>
      <output class="project-frame-position" aria-live="polite" aria-atomic="true">{loading}</output>
    </div>
    <input class="project-frame-range" type="range" min="0" max="0" value="0" step="1" aria-label="{position}" disabled>
    <p class="small project-video-note">{note}</p>
  </div>
</div>
</div>"""
