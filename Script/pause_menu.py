"""전투 중 ESC로 여는 음악 음량·음소거·복귀·종료 패널."""

from pico2d import pico2d

from background_music import BackgroundMusic
from game_clock import clock as scene_clock


class PauseMenu:
    bounds = (620, 280, 1300, 805)
    minus_button = (700, 580, 764, 636)
    plus_button = (1178, 580, 1242, 636)
    slider = (810, 580, 1148, 636)
    mute_button = (700, 502, 1242, 557)
    resume_button = (700, 412, 1242, 476)
    quit_button = (700, 324, 1242, 388)

    def __init__(self, music=None, *, clock=scene_clock):
        self.music = music if music is not None else BackgroundMusic()
        self.clock = clock
        self.visible = False
        self.quit_requested = False
        self.dragging = False

    def open(self):
        if self.visible:
            return
        self.visible = True
        self.clock.pause()
        if getattr(pico2d, "audio_on", False):
            pico2d.Mix_Pause(-1)

    def close(self):
        if not self.visible:
            return
        self.visible = False
        self.dragging = False
        self.clock.resume()
        if getattr(pico2d, "audio_on", False):
            pico2d.Mix_Resume(-1)

    def click(self, view, x, screen_y):
        self.dragging = False
        if view.hit(self.minus_button, x, screen_y):
            self.music.set_volume(self.music.volume_percent - 5)
        elif view.hit(self.plus_button, x, screen_y):
            self.music.set_volume(self.music.volume_percent + 5)
        elif view.hit(self.slider, x, screen_y):
            self.dragging = True
            self.drag_to(x)
        elif view.hit(self.mute_button, x, screen_y):
            self.music.toggle_mute()
        elif view.hit(self.resume_button, x, screen_y):
            self.close()
        elif view.hit(self.quit_button, x, screen_y):
            self.quit_requested = True
        else:
            return
        view.play_sound("ui_click")

    def drag_to(self, x):
        left, _, right, _ = self.slider
        self.music.set_volume(100 * (x - left) / (right - left))

    def draw(self, view):
        view.dim()
        view.rectangle(self.bounds, (23, 33, 47))
        view.rectangle(self.bounds, view.accent, False)
        view.centered_label(960, 751, "일시정지", 32, view.accent)
        view.label(700, 677, "음악 음량", 22)
        view.label(1178, 677, f"{self.music.volume_percent}%", 22, view.blue)
        view.draw_action_button(self.minus_button, "-", view.muted, 26)
        view.draw_action_button(self.plus_button, "+", view.muted, 26)
        left, _, right, _ = self.slider
        value_x = round(left + (right - left) * self.music.volume_percent / 100)
        view.rectangle((left, 602, right, 614), (65, 79, 95))
        view.rectangle((left, 602, value_x, 614), view.blue)
        view.rectangle((value_x - 6, 590, value_x + 6, 626), view.accent)
        view.draw_action_button(self.mute_button, "음악 켜기" if self.music.volume_percent == 0 else "음악 음소거", view.blue, 22)
        view.draw_action_button(self.resume_button, "게임으로 돌아가기", view.accent, 22)
        view.draw_action_button(self.quit_button, "게임 종료", view.red, 22)
        view.centered_label(960, 297, "Esc  게임으로 돌아가기", 16, view.muted)
