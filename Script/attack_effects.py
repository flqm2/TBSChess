"""공격 판정 시 재생하는 3열 × 2행 이펙트 시트."""

from dataclasses import dataclass

from pico2d import pico2d

from character_animation import ATTACK_SPEED
from skills import Effect

EFFECTS = {
    ("slayer", 0): "slayer_slash",
    ("slayer", 1): "slayer_thrust",
    ("warrior", 0): "warrior_slam",
    ("warrior", 1): "warrior_sweep",
    ("archer", 0): "archer_straight",
    ("archer", 1): "archer_fall",
    ("mage", 0): "mage_lightning",
    ("mage", 1): "mage_fireball",
    ("assassin", 0): "assassin_cut",
    ("assassin", 1): "assassin_flurry",
}
PER_CELL_EFFECTS = {
    "archer_straight", "archer_fall", "mage_lightning",
    "assassin_cut", "assassin_flurry",
    "gambler_heart", "gambler_spade", "gambler_club", "gambler_diamond",
}
GROUND_EFFECTS = {"warrior_slam", "archer_fall", "mage_lightning", "mage_fireball"}
EFFECT_SCALES = {"assassin_cut": 1.8, "assassin_flurry": 1.8}
FRAME_COUNT = 6
FPS = 18 * ATTACK_SPEED


@dataclass(frozen=True)
class Playback:
    name: str
    cells: tuple[tuple[int, int], ...]
    facing: int
    started: float


class AttackEffects:
    def __init__(self, directory):
        self.directory = directory
        self.images = {}
        self.playback: Playback | None = None

    def play(self, battle, now: float, *, cells=None) -> None:
        caster, pending = battle.current, battle.pending_skill
        name = EFFECTS.get((caster.character_id, pending.slot))
        cells = pending.cells if cells is None else cells
        if caster.character_id == "cardmaster" and pending.slot == 0 and battle.card_draw is not None:
            name = f"gambler_{battle.card_draw.suit.slug}"
            if pending.skill.effect is Effect.HEAL_ALLIES:
                cells = tuple(piece.position for piece in battle.board.living_pieces
                              if piece.team is caster.team and piece is not caster and piece.position in cells)
            elif pending.skill.effect is Effect.HEAL_STRIKE:
                cells = (caster.position,)
            elif pending.skill.effect in (Effect.SWAP, Effect.TELEPORT):
                cells = tuple(dict.fromkeys((caster.position, *cells)))
        if name is not None and cells:
            self.playback = Playback(name, cells, caster.facing, now)

    def playing(self, now: float) -> bool:
        return self.playback is not None and 0 <= now - self.playback.started < FRAME_COUNT / FPS

    def draw(self, now: float, cell_bounds) -> None:
        if not self.playing(now):
            return
        playback = self.playback
        if playback.name not in self.images:
            image = pico2d.load_image(str(self.directory / f"{playback.name}.png"))
            if image.w % 3 or image.h % 2:
                raise ValueError(f"공격 이펙트는 3열 × 2행 시트가 필요합니다: {playback.name}")
            self.images[playback.name] = image
        image = self.images[playback.name]
        frame = min(FRAME_COUNT - 1, int((now - playback.started) * FPS))
        row, column = divmod(frame, 3)
        frame_width, frame_height = image.w // 3, image.h // 2
        regions = (playback.cells,)
        if playback.name in PER_CELL_EFFECTS:
            regions = tuple((cell,) for cell in playback.cells)
        for cells in regions:
            bounds = tuple(cell_bounds(cell) for cell in cells)
            self._draw_region(image, playback, row, column, frame_width, frame_height, bounds)

    @staticmethod
    def _draw_region(image, playback, row, column, frame_width, frame_height, bounds) -> None:
        left = min(b[0] for b in bounds)
        bottom = min(b[1] for b in bounds)
        right = max(b[2] for b in bounds)
        top = max(b[3] for b in bounds)
        tile_width = bounds[0][2] - bounds[0][0]
        tile_height = bounds[0][3] - bounds[0][1]
        scale = EFFECT_SCALES.get(playback.name, 1.0)
        width = (right - left + tile_width * 0.4) * scale
        height = (top - bottom + tile_height * 0.4) * scale
        y = (bottom + top) / 2
        if playback.name in GROUND_EFFECTS:
            y += height * 0.25
        image.clip_composite_draw(column * frame_width, image.h - (row + 1) * frame_height,
                                   frame_width, frame_height, 0, "h" if playback.facing < 0 else "",
                                   (left + right) / 2, y, width, height)
