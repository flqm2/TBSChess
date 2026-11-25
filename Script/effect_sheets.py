"""영웅 이펙트 시트의 프레임 선택과 공통 텍스처 캐시."""

from ctypes import byref

from pico2d import pico2d


class EffectSheets:
    def __init__(self, directory):
        self.directory = directory
        self.images = {}

    def draw(self, name, frame, x, y, width, height, *, facing=1, angle=0, alpha=255, clip=None):
        columns = 4 if name == "gambler_box" else 3
        frames = columns * 2
        if name not in self.images:
            image = pico2d.load_image(str(self.directory / f"{name}.png"))
            aspect = 2 if name == "slayer_ground" else 1
            if image.w % columns or image.h % 2 or image.h // 2 != image.w // columns * aspect:
                raise ValueError(f"영웅 이펙트는 {columns}열 × 2행, 가로:세로 1:{aspect} 프레임이 필요합니다: {name}")
            self.images[name] = image
        image = self.images[name]
        frame = min(frames - 1, max(0, int(frame)))
        row, column = divmod(frame, columns)
        frame_width, frame_height = image.w // columns, image.h // 2
        previous_clip = pico2d.SDL_Rect()
        clipping = False
        if clip is not None:
            clipping = bool(pico2d.SDL_RenderIsClipEnabled(pico2d.renderer))
            pico2d.SDL_RenderGetClipRect(pico2d.renderer, byref(previous_clip))
            left, bottom, right, top = map(round, clip)
            rectangle = pico2d.SDL_Rect(left, pico2d.canvas_height - top, right - left, top - bottom)
            if clipping:
                pico2d.SDL_IntersectRect(byref(previous_clip), byref(rectangle), byref(rectangle))
            pico2d.SDL_RenderSetClipRect(pico2d.renderer, byref(rectangle))
        if alpha != 255:
            pico2d.SDL_SetTextureAlphaMod(image.texture, alpha)
        try:
            image.clip_composite_draw(column * frame_width, image.h - (row + 1) * frame_height,
                                      frame_width, frame_height, angle, "h" if facing < 0 else "",
                                      x, y, width, height)
        finally:
            if alpha != 255:
                pico2d.SDL_SetTextureAlphaMod(image.texture, 255)
            if clip is not None:
                pico2d.SDL_RenderSetClipRect(pico2d.renderer, byref(previous_clip) if clipping else None)
