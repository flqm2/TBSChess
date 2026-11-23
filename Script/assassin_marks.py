"""암살자별 표식 수를 붉은 세 조각 문양으로 표시한다."""

from pico2d import pico2d


class AssassinMarks:
    filenames = {1: "mark_stack_1.png", 2: "mark_stack_2.png", 3: "mark_active.png"}
    size = 64

    def __init__(self, directory):
        self.directory = directory
        self.images = {}

    def draw(self, piece, x: int, y: int, *, executed: bool = False) -> None:
        # 세 번째 표식으로 처치·부활하면 모델의 표식은 이미 초기화되어 있다.
        counts = (3,) if executed else (
            tuple(count for _, count in sorted(piece.marks.items()) if count > 0)
            if piece.current_hp > 0 else ()
        )
        for index, count in enumerate(counts):
            stack = min(3, count)
            if stack not in self.images:
                image = pico2d.load_image(str(self.directory / self.filenames[stack]))
                if (image.w, image.h) != (self.size, self.size):
                    raise ValueError("암살자 표식은 64×64 이미지여야 합니다.")
                pico2d.SDL_SetTextureScaleMode(image.texture, pico2d.SDL_ScaleModeNearest)
                self.images[stack] = image
            # 서로 다른 암살자의 스택을 더하지 않고 문양을 각각 표시한다.
            self.images[stack].draw(x - index * (self.size + 4), y, self.size, self.size)
