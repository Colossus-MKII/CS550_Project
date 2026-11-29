"""Existing media remains usable without JavaScript; enhancement is project-only."""

from html.parser import HTMLParser

import pytest

from learning.navigation import decorate_page
from learning.video_player import player


class Tags(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.tags = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


@pytest.mark.parametrize("language", ["zh", "en"])
def test_frame_controls_retain_original_native_media(language):
    native = '<video id="existing-clip" controls preload="none" poster="still.png"><source src="saved.mp4" type="video/mp4"></video>'
    rendered = player(native, language)
    assert native in rendered
    tags = Tags(rendered).tags
    video = next(attrs for tag, attrs in tags if tag == "video")
    assert video["id"] == "existing-clip" and "controls" in video
    assert video["preload"] == "none" and "autoplay" not in video
    panels = [attrs for tag, attrs in tags if tag == "div" and attrs.get("class") in {"project-video-controls", "project-frame-controls"}]
    assert len(panels) == 2 and all("hidden" in panel for panel in panels)
    step_buttons = [a for tag, a in tags if "data-video-frame-step" in a]
    assert {a["data-video-frame-step"] for a in step_buttons} == {"-1", "1"}
    assert all("disabled" in a for a in step_buttons)


@pytest.mark.parametrize("frame_rate", [0, -1, float("nan"), float("inf")])
def test_frame_controls_require_a_known_positive_frame_rate(frame_rate):
    with pytest.raises(ValueError, match="frame rate"):
        player('<video controls src="saved.mp4"></video>', "en", frame_rate)


def test_project_enhancement_does_not_attach_to_teaching_players():
    body = '<html><head><style></style></head><body><main><section id="start">' + player('<video controls src="saved.mp4"></video>', "en") + '</section><footer></footer></main></body></html>'
    project = decorate_page(body, "en", "results")
    learning = decorate_page(body, "en", "handbook")
    assert "cs550-project-video-view-v1" in project
    assert "cs550-project-video-view-v1" not in learning
