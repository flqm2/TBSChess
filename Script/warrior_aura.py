"""그린 보호막 이미지 시트를 3×3 타일 외곽에 맞춰 재생한다."""

from pico2d import pico2d

from passives import aura_cells
from piece import Team


class WarriorAura:
    inset = 4
    frames = 6
    fps = 6
    # 원본 512px 프레임에서 바닥 외곽선이 지나는 위치.
    footprint_left, footprint_right = 52, 456
    rear_base, front_cut, front_base = 204, 328, 444
    rear_height, front_height = 112, 84
    opacity = 210
    floor_color = (255, 236, 138)
    floor_opacity = 44

    def __init__(self, path):
        self.path = path
        self.image = None

    @classmethod
    def bounds(cls, board, warrior, cell_bounds) -> tuple[int, int, int, int]:
        cells = (warrior.position, *aura_cells(board, warrior))
        tiles = tuple(cell_bounds(cell) for cell in cells)
        return (min(tile[0] for tile in tiles) + cls.inset,
                min(tile[1] for tile in tiles) + cls.inset,
                max(tile[2] for tile in tiles) - cls.inset,
                max(tile[3] for tile in tiles) - cls.inset)

    @staticmethod
    def horizontal_limits(board, warrior, cell_bounds, *, boundary_open=None) -> tuple[int, int]:
        first, last = 0, board.columns - 1
        if not (board.boundary_open if boundary_open is None else boundary_open):
            if warrior.team is Team.BLUE:
                last = board.columns // 2 - 1
            else:
                first = board.columns // 2
        # 줄마다 조금 다른 실제 타일 경계 중 안쪽을 골라 경계막에 빛이 겹치지 않게 한다.
        return (max(cell_bounds((first, row))[0] for row in range(board.rows)),
                min(cell_bounds((last, row))[2] for row in range(board.rows)))

    def draw_floor(self, board, cell_bounds, rectangle, *, boundary_open=None) -> None:
        for warrior in board.living_pieces:
            if warrior.character_id != "warrior":
                continue
            left, bottom, right, top = self.bounds(board, warrior, cell_bounds)
            clip_left, clip_right = self.horizontal_limits(board, warrior, cell_bounds,
                                                           boundary_open=boundary_open)
            left, right = max(left, clip_left), min(right, clip_right)
            if left < right:
                rectangle((left, bottom, right, top), self.floor_color,
                          alpha=self.floor_opacity)

    def draw(self, board, now: float, cell_bounds, *, front: bool = False, boundary_open=None) -> None:
        warriors = tuple(piece for piece in board.living_pieces if piece.character_id == "warrior")
        if not warriors:
            return
        if self.image is None:
            image = pico2d.load_image(str(self.path))
            if image.w % 3 or image.h % 2 or image.w // 3 != image.h // 2:
                raise ValueError("워리어 보호막은 정사각형 6프레임의 3열 × 2행 시트가 필요합니다.")
            pico2d.SDL_SetTextureAlphaMod(image.texture, self.opacity)
            self.image = image
        image = self.image
        frame = int(now * self.fps) % self.frames
        row, column = divmod(frame, 3)
        frame_size = image.w // 3
        source_scale = frame_size / 512
        for warrior in warriors:
            left, bottom, right, top = self.bounds(board, warrior, cell_bounds)
            scale_x = (right - left) / (self.footprint_right - self.footprint_left)
            width = 512 * scale_x
            image_left = left - self.footprint_left * scale_x
            clip_left, clip_right = self.horizontal_limits(board, warrior, cell_bounds,
                                                           boundary_open=boundary_open)
            visible_left = max(image_left, clip_left)
            visible_right = min(image_left + width, clip_right)
            if visible_left >= visible_right:
                continue
            source_left = round((visible_left - image_left) / width * frame_size)
            source_right = round((visible_right - image_left) / width * frame_size)
            if source_left >= source_right:
                continue
            x = (visible_left + visible_right) / 2
            visible_width = visible_right - visible_left
            # 불꽃 높이는 고정하고, 사이의 옆면만 범위 높이에 맞춰 늘린다.
            # 한 프레임을 나눠 그려 앞뒤의 그림과 재생 프레임이 정확히 이어진다.
            front_scale = self.front_height / (self.front_base - self.front_cut)
            bands = ((self.front_cut, 512, bottom - (512 - self.front_base) * front_scale,
                      (512 - self.front_cut) * front_scale),) if front else (
                (0, self.rear_base, top, self.rear_height),
                (self.rear_base, self.front_cut, bottom + self.front_height,
                 top - bottom - self.front_height),
            )
            for start, end, dest_bottom, height in bands:
                source_top, source_bottom = round(start * source_scale), round(end * source_scale)
                image.clip_draw(column * frame_size + source_left,
                                image.h - row * frame_size - source_bottom,
                                source_right - source_left, source_bottom - source_top,
                                x, dest_bottom + height / 2, visible_width, height)
