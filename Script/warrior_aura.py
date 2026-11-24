"""워리어의 보호 범위를 타일에 맞춘 하나의 빛나는 테두리로 표시한다."""

from math import sin, tau

from passives import aura_cells


class WarriorAura:
    period = 2.4
    inset = 4

    @classmethod
    def bounds(cls, board, warrior, cell_bounds) -> tuple[int, int, int, int]:
        # 중앙 칸과 주변 8칸을 하나로 감싼다. 보드 밖으로 나간 범위는 잘린다.
        cells = (warrior.position, *aura_cells(board, warrior))
        tiles = tuple(cell_bounds(cell) for cell in cells)
        return (min(tile[0] for tile in tiles) + cls.inset,
                min(tile[1] for tile in tiles) + cls.inset,
                max(tile[2] for tile in tiles) - cls.inset,
                max(tile[3] for tile in tiles) - cls.inset)

    @classmethod
    def draw(cls, board, now: float, cell_bounds, rectangle) -> None:
        pulse = (1 + sin(now * tau / cls.period)) / 2
        for warrior in board.living_pieces:
            if warrior.character_id != "warrior":
                continue
            left, bottom, right, top = cls.bounds(board, warrior, cell_bounds)
            # 내부 칸을 채우지 않고 전체 외곽선에서 안쪽으로만 빛을 번지게 한다.
            for depth in range(10, 1, -1):
                alpha = round((1 - depth / 12) ** 2 * (48 + 28 * pulse))
                rectangle((left + depth, bottom + depth, right - depth, top - depth),
                          (235, 184, 77), filled=False, alpha=alpha)
            rectangle((left, bottom, right, top), (240, 195, 96),
                      filled=False, alpha=round(140 + 55 * pulse))
            rectangle((left + 1, bottom + 1, right - 1, top - 1), (255, 231, 172),
                      filled=False, alpha=round(100 + 60 * pulse))
            # 네 모서리의 밝은 꺾쇠도 같은 외곽선에 붙여 연속된 보호막을 만든다.
            length, thickness = 22, 2
            corners = (
                (left, bottom, left + length, bottom + thickness),
                (left, bottom, left + thickness, bottom + length),
                (right - length, bottom, right, bottom + thickness),
                (right - thickness, bottom, right, bottom + length),
                (left, top - thickness, left + length, top),
                (left, top - length, left + thickness, top),
                (right - length, top - thickness, right, top),
                (right - thickness, top - length, right, top),
            )
            for corner in corners:
                rectangle(corner, (255, 239, 197), alpha=round(165 + 55 * pulse))
