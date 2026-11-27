"""로비·전장 음악 전환, 공통 음량·음소거와 종료 시 정리."""

from pathlib import Path

from pico2d import pico2d


class BackgroundMusic:
    def __init__(self):
        root = Path(__file__).resolve().parents[1] / "Resource" / "Music"
        self.paths = {"lobby": root / "lobby.wav", "battle": root / "battle.mp3"}
        self.tracks = {}
        self.current = None
        self.volume_percent = 22
        self._last_volume = 22

    @property
    def volume(self):
        return round(self.volume_percent * 128 / 100)

    def sync(self, scene: str | None) -> None:
        if not getattr(pico2d, "audio_on", False):
            return
        if scene == self.current:
            return
        if scene is not None and scene not in self.paths:
            raise ValueError(f"알 수 없는 음악 화면: {scene}")
        if self.current is not None:
            self.tracks[self.current].stop()
        self.current = None
        if scene is not None:
            if scene not in self.tracks:
                self.tracks[scene] = pico2d.load_music(str(self.paths[scene]))
            track = self.tracks[scene]
            track.set_volume(self.volume)
            track.repeat_play()
            self.current = scene

    def set_volume(self, percent: int) -> None:
        self.volume_percent = max(0, min(100, round(percent)))
        if self.volume_percent:
            self._last_volume = self.volume_percent
        if self.current is not None:
            self.tracks[self.current].set_volume(self.volume)

    def toggle_mute(self) -> None:
        self.set_volume(0 if self.volume_percent else self._last_volume)

    def close(self) -> None:
        if self.current is not None:
            self.tracks[self.current].stop()
        self.current = None
        self.tracks.clear()
