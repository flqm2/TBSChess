"""영웅 스킬별 범위·타격 순서와 그린 이펙트 시트의 재생."""

from dataclasses import dataclass
from math import atan2, cos, hypot, sin
from random import Random

from character_animation import ATTACK_SPEED, attack_duration, attack_impact_time
from effect_sheets import EffectSheets


@dataclass(frozen=True)
class HeroCast:
    role: str
    origin: tuple[int, int]
    facing: int
    cells: tuple[tuple[int, int], ...]
    started: float


@dataclass(frozen=True)
class ArrowDrop:
    cell: tuple[int, int]
    started: float
    x: float
    y: float


class HeroEffects:
    roles = {"slayer", "warrior", "archer", "mage"}
    # 준비 모션과 낙하를 합친 전체 시전 시간이다.
    rain_seconds = 2.0
    arrow_cycle = 0.24
    arrow_interval = 0.075
    breath_step = 0.24
    breath_seconds = 0.5
    slayer_windup = 0.2
    slayer_afterglow = 0.55
    dragon_width, dragon_height = 300, 340
    dragon_mouth = (0.85, 0.36)
    breath_emitter = (0.03, 0.54)

    def __init__(self, directory):
        self.sheets = EffectSheets(directory)
        self.cast: HeroCast | None = None
        self.arrows: tuple[ArrowDrop, ...] = ()
        # 전투의 카드·명중 추첨과 분리한 시각 효과 전용 난수다.
        self.random = Random()

    def sync(self, battle, now):
        pending = battle.pending_skill
        caster = battle.current
        self.cast = (HeroCast(caster.character_id, caster.position, caster.facing, pending.cells, now)
                     if pending is not None and pending.hero_skill and caster.character_id in self.roles
                     else None)
        self.arrows = ()
        if self.cast is not None and self.cast.role == "archer":
            drops = []
            for cell in self.cast.cells:
                start = self.random.uniform(0, self.arrow_interval / 2)
                while start + self.arrow_cycle <= self.rain_seconds - 8 / (14 * ATTACK_SPEED):
                    drops.append(ArrowDrop(cell, start, self.random.uniform(0.22, 0.78),
                                           self.random.uniform(0.2, 0.8)))
                    start += self.arrow_interval
            self.arrows = tuple(drops)

    @staticmethod
    def column_groups(cast):
        columns = sorted({cell[0] for cell in cast.cells},
                         key=lambda x: (x - cast.origin[0]) * cast.facing)
        return tuple(tuple(cell for cell in cast.cells if cell[0] == column) for column in columns)

    def impacts(self):
        cast = self.cast
        if cast is None:
            return ()
        if cast.role == "archer":
            start = 8 / (14 * ATTACK_SPEED)
            return tuple((start + next(drop.started for drop in self.arrows if drop.cell == cell)
                          + self.arrow_cycle / 2, (cell,)) for cell in cast.cells)
        impact = attack_impact_time(cast.role, 2)
        if cast.role == "warrior":
            center = (cast.origin[0] + 2 * cast.facing, cast.origin[1])
            return ((impact, tuple(cell for cell in cast.cells if cell == center)),
                    (impact + 4 / 12, tuple(cell for cell in cast.cells if cell != center)))
        if cast.role == "mage":
            return tuple((impact + index * self.breath_step, cells)
                         for index, cells in enumerate(self.column_groups(cast)))
        return ((impact, cast.cells),)

    def duration(self):
        cast = self.cast
        if cast is None:
            return 0.0
        base = attack_duration(cast.role, 2)
        if cast.role == "archer":
            return max(base, self.rain_seconds)
        if cast.role == "slayer":
            return max(base, attack_impact_time("slayer", 2) + self.slayer_afterglow)
        impacts = self.impacts()
        tail = self.breath_seconds if cast.role == "mage" else 0.3
        return max(base, max((time for time, _ in impacts), default=0) + tail)

    @staticmethod
    def anchor(cell, cell_bounds):
        left, bottom, right, top = cell_bounds(cell)
        return (left + right) / 2, bottom + 30, right - left, top - bottom

    def dragon_position(self, cell_bounds):
        x, foot, width, _ = self.anchor(self.cast.origin, cell_bounds)
        return x - self.cast.facing * width * 0.75, foot + 109

    def breath_origin(self, cell_bounds):
        x, y = self.dragon_position(cell_bounds)
        u, v = self.dragon_mouth
        return (x + self.cast.facing * (u - 0.5) * self.dragon_width,
                y + (0.5 - v) * self.dragon_height)

    def draw_behind(self, now, cell_bounds):
        cast = self.cast
        if cast is None or cast.role != "mage":
            return
        age = now - cast.started
        reveal = 7 / (14 * ATTACK_SPEED)
        if not reveal <= age < self.duration():
            return
        x, y = self.dragon_position(cell_bounds)
        frame = min(5, int((age - reveal) * 14 * ATTACK_SPEED))
        alpha = round(225 * min(1.0, max(0.0, (self.duration() - age) / 0.2)))
        self.sheets.draw("mage_dragon", frame, x, y, self.dragon_width, self.dragon_height,
                         facing=cast.facing, alpha=alpha)

    def draw(self, now, cell_bounds):
        cast = self.cast
        if cast is None or not cast.cells:
            return
        age = now - cast.started
        if cast.role == "archer":
            start = 8 / (14 * ATTACK_SPEED)
            if age < start - 1e-8 or age >= self.rain_seconds - 1e-8:
                return
            for drop in self.arrows:
                t = age - start - drop.started
                if not 0 <= t < self.arrow_cycle:
                    continue
                frame = min(5, int(t / self.arrow_cycle * 6))
                left, bottom, right, top = cell_bounds(drop.cell)
                width, height = right - left, top - bottom
                x, floor = left + drop.x * width, bottom + drop.y * height
                sprite_height = height * 1.5
                self.sheets.draw("archer_arrow", frame, x, floor + sprite_height * 0.36,
                                 width * 0.58, sprite_height)
            return
        impact = attack_impact_time(cast.role, 2)
        if cast.role == "warrior":
            center = (cast.origin[0] + 2 * cast.facing, cast.origin[1])
            t = age - (impact - 2 / 12)
            if center in cast.cells and 0 <= t < 6 / 12:
                x, foot, width, height = self.anchor(center, cell_bounds)
                self.sheets.draw("warrior_flail", int(t * 12), x, foot + height * 0.86,
                                 width * 2.2, height * 2.7)
            t = age - impact
            if 0 <= t < 6 / 12:
                for cell in cast.cells:
                    if cell == center:
                        continue
                    x, foot, width, height = self.anchor(cell, cell_bounds)
                    self.sheets.draw("warrior_rocks", int(t * 12), x, foot + height * 0.55,
                                     width * 1.5, height * 1.8,
                                     facing=1 if cell[0] > center[0] else -1)
            return
        if cast.role == "slayer":
            t = age - impact + self.slayer_windup
            lifetime = self.slayer_windup + self.slayer_afterglow
            if not 0 <= t < lifetime:
                return
            boxes = tuple(cell_bounds(cell) for cell in cast.cells)
            left, right = min(b[0] for b in boxes), max(b[2] for b in boxes)
            bottom, top = min(b[1] for b in boxes), max(b[3] for b in boxes)
            alpha = round(230 * min(1.0, (lifetime - t) / 0.2))
            fall = (top - bottom) * 0.08 * max(0, 1 - t / self.slayer_windup)
            # 지정한 원본의 곡선 검기를 2×4 전체에 한 번에 표시한다.
            # 준비 2프레임 뒤인 13번 타격 프레임에 시트의 최대 타격 장면을 맞춘다.
            for bounds in boxes:
                self.sheets.draw("slayer_ground", min(5, int((t + 1e-8) * 10)), (left + right) / 2,
                                 (bottom + top) / 2 + fall, right - left, top - bottom,
                                 facing=cast.facing, alpha=alpha, clip=bounds)
            return
        if cast.role == "mage" and impact <= age < self.duration():
            groups = self.column_groups(cast)
            index = min(len(groups) - 1, int((age - impact) / self.breath_step))
            targets = tuple(self.anchor(cell, cell_bounds) for cell in groups[index])
            target_x = sum(p[0] for p in targets) / len(targets) + cast.facing * targets[0][2] * 0.35
            target_y = sum(p[1] for p in targets) / len(targets)
            origin_x, origin_y = self.breath_origin(cell_bounds)
            dx, dy = target_x - origin_x, target_y - origin_y
            # 시트의 좁은 발사구(가로 3%)를 용의 실제 입에 고정한다.
            # 용이 쏘는 하나의 넓은 불길의 끝이 가까운 열부터 지면을 훑는다.
            length = hypot(dx, dy) / 0.94
            height = targets[0][3] * 3.6
            angle = atan2(dy, dx)
            u, v = self.breath_emitter
            along, across = (0.5 - u) * length, (0.5 - v) * height
            center_x = origin_x + along * cos(angle) + across * sin(angle)
            center_y = origin_y + along * sin(angle) - across * cos(angle)
            frame = 5 if self.duration() - age < 0.15 else 2 + int((age - impact) * 12) % 3
            self.sheets.draw("mage_breath", frame, center_x, center_y, length, height, angle=angle)
