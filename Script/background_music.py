"""전투용 MP3 한 곡의 반복 재생과 화면 전환·종료 시 정리."""

from pathlib import Path

from pico2d import pico2d


class BattleMusic:
    volume = 28  # 0~128. 스킬·피격 효과음보다 작게 재생한다.

    def __init__(self):
        self.path = Path(__file__).resolve().parents[1] / "Resource" / "Music" / "battle.mp3"
        self.track = None
        self.playing = False

    def sync(self, active: bool) -> None:
        if not getattr(pico2d, "audio_on", False):
            return
        if active and not self.playing:
            if self.track is None:
                self.track = pico2d.load_music(str(self.path))
                self.track.set_volume(self.volume)
            self.track.repeat_play()
            self.playing = True
        elif not active and self.playing:
            self.track.stop()
            self.playing = False

    def close(self) -> None:
        if self.playing:
            self.track.stop()
        self.playing = False
        self.track = None
