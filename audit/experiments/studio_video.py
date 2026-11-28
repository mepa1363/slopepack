"""Record the operator and client pages of the synthetic Studio journey."""

import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from playwright.sync_api import Browser


def record(folder):
    folder.mkdir()
    original_page = Browser.new_page
    original_close = Browser.close
    captures = {}

    def with_video(self, *args, **kwargs):
        width = kwargs.get("viewport", {}).get("width")
        if width not in {1440, 375}:
            return original_page(self, *args, **kwargs)
        size = {"width": 960, "height": 600} if width == 1440 else {"width": 375, "height": 812}
        page = original_page(self, *args, **kwargs, record_video_dir=folder, record_video_size=size)
        label = "operator" if width == 1440 else "client-mobile"
        captures.setdefault(self, []).append((label, page))
        return page

    def finish(self, *args, **kwargs):
        for label, page in captures.pop(self, []):
            video = page.video
            page.context.close()
            video.path().rename(folder / f"{label}.webm")
        return original_close(self, *args, **kwargs)

    with patch.object(Browser, "new_page", with_video), patch.object(Browser, "close", finish):
        return pytest.main(["-q", "tests/studio/test_journey.py::test_studio_browser_journey"])


if __name__ == "__main__":
    sys.exit(record(Path(sys.argv[1]).resolve()))
