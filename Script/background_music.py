"""로비·편성·전투 음악의 연속 재생과 음량 전환."""

from pathlib import Path
from time import monotonic

from pico2d import pico2d


class BackgroundMusic:
    preparation_gain = .35
    fade_seconds = .9

    def __init__(self):
        root = Path(__file__).resolve().parents[1] / "Resource" / "Music"
        self.paths = {"lobby": root / "lobby.wav", "battle": root / "battle.mp3"}
        self.tracks = {}
        self.current = None
        self.scene = None
        self.volume_percent = 22
        self._last_volume = 22
        self._gain = self._fade_from = self._target_gain = 1.0
        self._fade_started = 0.0
        self._applied_volume = None

    @property
    def volume(self):
        return round(self.volume_percent * 128 / 100)

    def _apply_volume(self):
        value = round(self.volume * self._gain)
        if self.current is not None and value != self._applied_volume:
            self.tracks[self.current].set_volume(value)
            self._applied_volume = value

    def sync(self, scene: str | None) -> None:
        if not getattr(pico2d, "audio_on", False):
            return
        if scene not in (None, "lobby", "preparation", "battle"):
            raise ValueError(f"알 수 없는 음악 화면: {scene}")
        now = monotonic()
        target = self.preparation_gain if scene == "preparation" else 1.0
        key = "battle" if scene == "preparation" else scene
        changed = key != self.current
        if changed:
            if self.current is not None:
                self.tracks[self.current].stop()
            self.current = None
            self._applied_volume = None
            self._gain = self.preparation_gain if scene == "battle" else target
            if key is not None:
                if key not in self.tracks:
                    self.tracks[key] = pico2d.load_music(str(self.paths[key]))
                self.current = key
                self._apply_volume()
                self.tracks[key].repeat_play()
        if changed or scene != self.scene:
            self._fade_from, self._target_gain = self._gain, target
            self._fade_started = now
            self.scene = scene
        progress = min(1.0, max(0.0, (now - self._fade_started) / self.fade_seconds))
        eased = progress * progress * (3 - 2 * progress)
        self._gain = self._fade_from + (self._target_gain - self._fade_from) * eased
        self._apply_volume()

    def set_volume(self, percent: int) -> None:
        self.volume_percent = max(0, min(100, round(percent)))
        if self.volume_percent:
            self._last_volume = self.volume_percent
        self._apply_volume()

    def toggle_mute(self) -> None:
        self.set_volume(0 if self.volume_percent else self._last_volume)

    def close(self) -> None:
        if self.current is not None:
            self.tracks[self.current].stop()
        self.current = self.scene = None
        self.tracks.clear()
