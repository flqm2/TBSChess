"""설정 메뉴가 열린 시간을 제외하는 화면·전투 공통 시계."""

from time import monotonic


class GameClock:
    def __init__(self, source=monotonic):
        self._source = source
        self._offset = 0.0
        self._paused_at = None

    def now(self):
        return (self._source() if self._paused_at is None else self._paused_at) - self._offset

    def pause(self):
        if self._paused_at is None:
            self._paused_at = self._source()

    def resume(self):
        if self._paused_at is not None:
            self._offset += self._source() - self._paused_at
            self._paused_at = None


clock = GameClock()


def now():
    return clock.now()
