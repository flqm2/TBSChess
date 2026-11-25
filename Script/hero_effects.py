"""영웅 스킬별 범위·타격 순서와 그린 이펙트 시트의 재생."""

from dataclasses import dataclass
from math import atan2, hypot

from character_animation import ATTACK_SPEED, attack_duration, attack_impact_time
from effect_sheets import EffectSheets


@dataclass(frozen=True)
class HeroCast:
    role: str
    origin: tuple[int, int]
    facing: int
    cells: tuple[tuple[int, int], ...]
    started: float


class HeroEffects:
    roles = {"slayer", "warrior", "archer", "mage"}
    rain_seconds = 3.0
    arrow_cycle = 0.45
    breath_step = 0.16

    def __init__(self, directory):
        self.sheets = EffectSheets(directory)
        self.cast: HeroCast | None = None

    def sync(self, battle, now):
        pending = battle.pending_skill
        caster = battle.current
        self.cast = (HeroCast(caster.character_id, caster.position, caster.facing, pending.cells, now)
                     if pending is not None and pending.hero_skill and caster.character_id in self.roles
                     else None)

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
            return tuple((start + (self.arrow_cycle / 2 - index * 0.05) % self.arrow_cycle, (cell,))
                         for index, cell in enumerate(cast.cells))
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
            return max(base, 8 / (14 * ATTACK_SPEED) + self.rain_seconds)
        if cast.role == "slayer":
            return max(base, attack_impact_time("slayer", 2) + 1.2)
        impacts = self.impacts()
        return max(base, max((time for time, _ in impacts), default=0) + 0.3)

    @staticmethod
    def anchor(cell, cell_bounds):
        left, bottom, right, top = cell_bounds(cell)
        return (left + right) / 2, bottom + 30, right - left, top - bottom

    def draw_behind(self, now, cell_bounds):
        cast = self.cast
        if cast is None or cast.role != "mage":
            return
        age = now - cast.started
        reveal = 7 / (14 * ATTACK_SPEED)
        if not reveal <= age < self.duration():
            return
        x, foot, width, _ = self.anchor(cast.origin, cell_bounds)
        frame = min(5, int((age - reveal) * 14 * ATTACK_SPEED))
        alpha = round(225 * min(1.0, max(0.0, (self.duration() - age) / 0.2)))
        self.sheets.draw("mage_dragon", frame, x - cast.facing * width * 0.75,
                         foot + 109, 300, 340, facing=cast.facing, alpha=alpha)

    def draw(self, now, cell_bounds):
        cast = self.cast
        if cast is None or not cast.cells:
            return
        age = now - cast.started
        if cast.role == "archer":
            start = 8 / (14 * ATTACK_SPEED)
            if age < start - 1e-8 or age >= start + self.rain_seconds - 1e-8:
                return
            for index, cell in enumerate(cast.cells):
                frame = int(((age - start + index * 0.05) % self.arrow_cycle) / self.arrow_cycle * 6)
                x, foot, width, height = self.anchor(cell, cell_bounds)
                self.sheets.draw("archer_arrow", frame, x, foot + height * 0.68,
                                 width * 0.9, height * 2.1)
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
            t = age - impact
            if not 0 <= t < 1.2:
                return
            boxes = tuple(cell_bounds(cell) for cell in cast.cells)
            left, right = min(b[0] for b in boxes), max(b[2] for b in boxes)
            bottom, top = min(b[1] for b in boxes), max(b[3] for b in boxes)
            size = max(right - left + 60, (top - bottom) * 0.9)
            alpha = round(255 * min(1.0, (1.2 - t) / 0.3))
            self.sheets.draw("slayer_ground", min(5, int(t * 10)), (left + right) / 2,
                             (bottom + top) / 2 + size * 0.28, size, size, facing=cast.facing, alpha=alpha)
            return
        if cast.role == "mage" and impact <= age < self.duration():
            groups = self.column_groups(cast)
            count = min(len(groups), 1 + int((age - impact) / self.breath_step))
            if not count:
                return
            targets = tuple(self.anchor(cell, cell_bounds) for cell in groups[count - 1])
            target_x = sum(p[0] for p in targets) / len(targets) + cast.facing * targets[0][2] * 0.4
            target_y = sum(p[1] for p in targets) / len(targets)
            x, foot, _, _ = self.anchor(cast.origin, cell_bounds)
            origin_y = foot + 178
            dx, dy = target_x - x, target_y - origin_y
            frame = 5 if self.duration() - age < 0.15 else 2 + int((age - impact) * 12) % 3
            self.sheets.draw("mage_breath", frame, (x + target_x) / 2,
                             (origin_y + target_y) / 2, hypot(dx, dy) * 1.12,
                             targets[0][3] * 3.2, angle=atan2(dy, dx))
