"""3×3 타일 외곽에서 노란 기운이 솟아오르는 워리어 보호막."""

from ctypes import byref, c_int
from math import ceil, hypot, sin, tau

from pico2d import pico2d

from passives import aura_cells


class WarriorAura:
    inset = 4
    spacing = 18
    height = 110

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
    def mesh(cls, board, now: float, cell_bounds, *, front: bool = False) -> list:
        vertices = []
        for warrior in board.living_pieces:
            if warrior.character_id != "warrior":
                continue
            left, bottom, right, top = cls.bounds(board, warrior, cell_bounds)
            edges = (((left, bottom), (right, bottom)),) if front else (
                ((left, top), (right, top)),
                ((left, bottom), (left, top)),
                ((right, bottom), (right, top)),
            )
            phase = now * tau / 1.4 + sum(map(ord, warrior.identifier)) * 0.13
            for index, (start, end) in enumerate(edges):
                cls._wall(vertices, start, end, phase + index * 1.7, front)
        return vertices

    @classmethod
    def _wall(cls, vertices, start, end, phase, front):
        dx, dy = end[0] - start[0], end[1] - start[1]
        steps = max(6, ceil(hypot(dx, dy) / cls.spacing))
        base, middle, tips = [], [], []
        for index in range(steps + 1):
            x, y = start[0] + dx * index / steps, start[1] + dy * index / steps
            height = (cls.height if index % 2 else 25) + 17 * sin(phase + index * 1.83)
            sway = 8 * sin(phase * 0.8 + index * 1.31)
            # 세로 방향의 벽도 기운의 끝을 옆으로 흔들어 두께가 보이게 한다.
            sideways = sway + (9 if dx == 0 else 0)
            base.append((x, y))
            middle.append((x + sideways * 0.45, y + height * 0.45))
            tips.append((x + sideways, y + height))
        lower = (255, 204, 12, 48 if front else 72)
        upper = (255, 237, 35, 22 if front else 35)
        fade = (255, 247, 105, 5)
        for index in range(steps):
            cls._quad(vertices, base[index], base[index + 1], middle[index + 1], middle[index],
                      lower, lower, upper, upper)
            cls._quad(vertices, middle[index], middle[index + 1], tips[index + 1], tips[index],
                      upper, upper, fade, fade)
        cls._stroke(vertices, base, 14, (255, 203, 0, 65))
        cls._stroke(vertices, base, 4, (255, 245, 100, 240))
        cls._stroke(vertices, tips, 9, (255, 220, 0, 45))
        cls._stroke(vertices, tips, 2.5, (255, 247, 70, 210))
        for index in range(1, steps, 2):
            cls._stroke(vertices, (base[index], middle[index], tips[index]),
                        2, (255, 255, 167, 170 if front else 205))

    @staticmethod
    def _quad(vertices, a, b, c, d, ca, cb, cc, cd):
        vertices.extend(((a, ca), (b, cb), (c, cc), (a, ca), (c, cc), (d, cd)))

    @classmethod
    def _stroke(cls, vertices, points, width, color):
        for a, b in zip(points, points[1:]):
            dx, dy = b[0] - a[0], b[1] - a[1]
            length = hypot(dx, dy)
            if not length:
                continue
            nx, ny = -dy / length * width / 2, dx / length * width / 2
            cls._quad(vertices, (a[0] + nx, a[1] + ny), (b[0] + nx, b[1] + ny),
                      (b[0] - nx, b[1] - ny), (a[0] - nx, a[1] - ny),
                      color, color, color, color)

    @classmethod
    def draw(cls, board, now: float, cell_bounds, *, front: bool = False) -> None:
        mesh = cls.mesh(board, now, cell_bounds, front=front)
        if not mesh:
            return
        vertices = (pico2d.SDL_Vertex * len(mesh))(*(
            pico2d.SDL_Vertex(pico2d.SDL_FPoint(x, pico2d.canvas_height - 1 - y),
                             pico2d.SDL_Color(*color), pico2d.SDL_FPoint(0, 0))
            for (x, y), color in mesh
        ))
        blend = c_int()
        pico2d.SDL_GetRenderDrawBlendMode(pico2d.renderer, byref(blend))
        pico2d.SDL_SetRenderDrawBlendMode(pico2d.renderer, pico2d.SDL_BLENDMODE_BLEND)
        try:
            if pico2d.SDL_RenderGeometry(pico2d.renderer, None, vertices, len(mesh), None, 0) < 0:
                raise OSError("워리어 보호막을 그릴 수 없습니다.")
        finally:
            pico2d.SDL_SetRenderDrawBlendMode(pico2d.renderer, blend.value)
