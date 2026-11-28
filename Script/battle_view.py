"""pico2d 표시와 화면 좌표 변환. 이동 판정은 Prototype의 공통 규칙을 사용한다."""

import os
from ctypes import byref, c_int
from dataclasses import dataclass
from math import cos, pi, sin, tau
from pathlib import Path
from game_clock import now as monotonic

from pico2d import pico2d

from arena_view import ArenaView
from assassin_marks import AssassinMarks
from attack_effects import AttackEffects
from box_effects import BoxEffects
from character_animation import ATTACK_SPEED, CLIPS, CharacterAnimations, attack_duration, attack_impact_time, backshot_progress
from death_presentation import DeathPresentation
from character_data import CHARACTERS
from cards import Suit
from dice_view import DiceView
from hero_effects import HeroEffects
from passives import DESCRIPTIONS
from piece import Job, Piece, Team
from portraits import damage_tint, load_grayscale_portrait, load_portrait
from prototype import ActionMode, Prototype
from sound_effects import SoundEffects
from skills import Effect
from warrior_aura import WarriorAura
from ui_theme import ArenaTheme


CANVAS_WIDTH, CANVAS_HEIGHT = 1920, 1080
# Full HD 배경의 줄별 타일 경계. 청팀과 홍팀 경계 사이의 수로는 클릭 범위에서 제외한다.
TILE_COLUMN_EDGES = (
    ((413, 552, 692, 831, 971), (1015, 1155, 1294, 1433, 1572)),
    ((413, 554, 693, 832, 973), (1016, 1156, 1295, 1434, 1574)),
    ((413, 555, 694, 833, 973), (1017, 1157, 1296, 1435, 1576)),
    ((413, 555, 695, 834, 974), (1018, 1158, 1297, 1437, 1577)),
)
TILE_ROW_EDGES = (260, 388, 518, 646, 773)
ROW_COLUMNS = tuple(
    (*zip(blue, blue[1:]), *zip(red, red[1:])) for blue, red in TILE_COLUMN_EDGES
)
ROWS = tuple((CANVAS_HEIGHT - bottom, CANVAS_HEIGHT - top)
             for top, bottom in zip(TILE_ROW_EDGES, TILE_ROW_EDGES[1:]))
PIECE_FOOT_INSET = 22
PIECE_HEIGHT = 160


@dataclass(frozen=True)
class RetreatMotion:
    piece_id: str
    origin: tuple[int, int]
    destination: tuple[int, int]
    started: float

    def offset(self, now: float, position: tuple[int, int], cell_center) -> tuple[int, int]:
        progress = backshot_progress(now - self.started)
        origin_x, origin_y = cell_center(self.origin)
        target_x, target_y = cell_center(self.destination)
        base_x, base_y = cell_center(position)
        return (round(origin_x + (target_x - origin_x) * progress - base_x),
                round(origin_y + (target_y - origin_y) * progress - base_y))


class BattleView:
    width, height = CANVAS_WIDTH, CANVAS_HEIGHT
    hud_x = 94
    action_panel = (460, 89, 1726, 228)
    attack_button = (460, 89, 1084, 228)
    move_button = (1102, 89, 1726, 228)
    action_back_button = (1498, 89, 1726, 228)
    restart_button = (1102, 89, 1726, 228)
    menu_card = (1008, 159, 52, 73)
    passive_icon = (228, 91, 344, 123)
    background = ArenaTheme.background
    text = ArenaTheme.text
    muted = ArenaTheme.muted
    blue = ArenaTheme.blue
    red = ArenaTheme.red
    accent = ArenaTheme.gold
    card_reveal_seconds = 0.8 / ATTACK_SPEED
    hit_feedback_seconds = 0.8 / ATTACK_SPEED
    cast_flash_seconds = 0.22 / ATTACK_SPEED
    movement_labels = {Job.MELEE: "상하좌우 1칸", Job.RANGED: "대각선 1칸", Job.JOKER: "전 방향 1칸"}

    def __init__(self, game: Prototype | None = None):
        self.game = game
        root = Path(__file__).resolve().parents[1]
        fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
        font = next((p for p in (fonts / "malgun.ttf", fonts / "gulim.ttc") if p.is_file()), None)
        if font is None:
            raise FileNotFoundError("한국어 표시를 위한 맑은 고딕 또는 굴림 글꼴이 필요합니다.")
        bold = fonts / "malgunbd.ttf"
        self.fonts = {size: pico2d.load_font(str(bold if size >= 26 and bold.is_file() else font), size)
                      for size in (14, 16, 18, 20, 22, 26, 32, 46, 64, 72)}
        self.resource_dir = root / "Resource"
        self.images = {}
        self.sprite_layouts = {}
        self.portraits = {}
        for character in CHARACTERS:
            name = character.image_name
            self.images[name], self.sprite_layouts[name] = load_portrait(self.resource_dir / name)
            path = Path(name).with_name("portrait.png")
            self.portraits[path] = pico2d.load_image(str(self.resource_dir / path))
        self.grayscale_portraits = {}
        self.character_animations = CharacterAnimations(self.resource_dir, self.sprite_layouts)
        self.attack_effects = AttackEffects(self.resource_dir / "Effects")
        self.hero_effects = HeroEffects(self.resource_dir / "Effects" / "Hero")
        self.box_effects = BoxEffects(self.hero_effects.sheets)
        self.sounds = SoundEffects(self.resource_dir / "Sounds")
        self.assassin_marks = AssassinMarks(self.resource_dir / "Effects" / "AssassinMark")
        self.warrior_aura = WarriorAura(self.resource_dir / "Effects" / "warrior_aura.png")
        self.death_presentation = DeathPresentation()
        self._scene_image = None
        self.arena = ArenaView(self.resource_dir / "Arena")
        card_dir = self.resource_dir / "Cards"
        self.card_faces = {suit: pico2d.load_image(str(card_dir / f"ace_{suit.slug}.png")) for suit in Suit}
        self.card_back = pico2d.load_image(str(card_dir / "back.png"))
        self.dice_view = DiceView(self.resource_dir / "die_face.png", sounds=self.sounds)
        self.help_button = (self.width - 91, 22, self.width - 29, 80)
        self.hover: tuple[int, int] | None = None
        self._pointer = None
        self.passive_hovered = False
        self._combat_battle = None
        self._shown_attack = None
        self._attack_started = 0.0
        self._attack_paused_at: float | None = None
        self._retreat_motion: RetreatMotion | None = None
        self._shown_cast = None
        self._cast_started = 0.0
        self._shown_draw = None
        self._draw_started = 0.0
        self._shown_action_mode = None
        self._action_changed_at = None
        self._notice_battle = None
        self._notice_index = -1
        self._notice_until = 0.0
        self._stack_order = ()
        self._stack_from = ()
        self._stack_started = 0.0
        self._shown_stun_skips = ()
        self._stun_visible_until = {}

    def play_sound(self, name):
        sounds = getattr(self, "sounds", None)
        if sounds is not None:
            sounds.play(name)

    def point_at(self, x: int, screen_y: int) -> None:
        self._pointer = (x, self.height - 1 - screen_y)
        self.hover = self.cell_at_pixel(x, screen_y)
        left, bottom, right, top = self.passive_icon
        self.passive_hovered = left <= x <= right and bottom <= self.height - 1 - screen_y <= top

    def card_revealing(self, battle: Prototype) -> bool:
        if battle.card_draw is not self._shown_draw:
            self._shown_draw = battle.card_draw
            self._draw_started = monotonic()
            if battle.card_draw is not None and not battle.card_draw.redraw:
                sounds = getattr(self, "sounds", None)
                if sounds is not None:
                    sounds.play("cardmaster/skill2_shuffle", end=.36)
        return self._shown_draw is not None and monotonic() - self._draw_started < self.card_reveal_seconds

    def initiative_revealing(self, battle: Prototype) -> bool:
        if self.arena.waiting(battle, monotonic()):
            return True
        final = battle.final_battle
        return self.dice_view.showing(battle.initiative, delay=0.8 if final and final.sudden_death else 0.0)

    def _sync_combat(self, battle: Prototype, real_now: float) -> float:
        if battle is not self._combat_battle:
            self._combat_battle = battle
            self._shown_attack = self._shown_cast = None
            self._attack_paused_at = None
            self._retreat_motion = None
            self.death_presentation.reset(real_now)
            self.attack_effects.playback = None
            self.hero_effects.cast = None
            self.box_effects.step = None
        now = self.death_presentation.advance(real_now)
        if battle.pending_skill is not self._shown_attack:
            self._shown_attack = battle.pending_skill
            self._attack_started = now
            self._attack_paused_at = None
            self._retreat_motion = None
            pending = battle.pending_skill
            if pending is not None and pending.skill.effect is Effect.RETREAT:
                destination = battle.retreat_destination(battle.current)
                if destination is not None:
                    self._retreat_motion = RetreatMotion(battle.current.identifier,
                                                        battle.current.position, destination, now)
            self.hero_effects.sync(battle, now)
        if battle.last_cast is not self._shown_cast:
            self._shown_cast = battle.last_cast
            self._cast_started = now
        self.character_animations.sync(battle, now)
        self.death_presentation.sync(battle, now, CLIPS)
        self.box_effects.sync(battle, now)
        sounds = getattr(self, "sounds", None)
        if sounds is not None:
            sounds.sync(battle)
        self.arena.sync(battle, real_now, ready=battle.pending_skill is None and not self._showing_impact(now))
        return now

    def _attack_duration(self, battle: Prototype) -> float:
        return max(attack_duration(battle.current.character_id, battle.pending_skill.slot),
                   self.hero_effects.duration())

    def attack_elapsed(self, now: float) -> float:
        if self._attack_paused_at is not None:
            now = self._attack_paused_at
        return max(0.0, now - self._attack_started)

    def _update_attack(self, battle: Prototype, now: float, real_now: float) -> None:
        character_id = battle.current.character_id
        impact_time = attack_impact_time(character_id, battle.pending_skill.slot)
        sounds = getattr(self, "sounds", None)
        if sounds is not None:
            impacts = self.hero_effects.impacts() if self.hero_effects.cast is not None else ()
            first_hit = min((time for time, cells in impacts if cells), default=None)
            cue_time = first_hit if first_hit is not None else impact_time
            if cue_time is None:
                cue_time = self._attack_duration(battle)
            sounds.update_attack(battle, self.attack_elapsed(now), cue_time, self._attack_duration(battle))
        if self.hero_effects.cast is not None:
            for time, cells in self.hero_effects.impacts():
                if self.attack_elapsed(now) + 1e-8 >= time and battle.apply_pending_impact(cells):
                    self._sync_combat(battle, real_now)
        elif (impact_time is not None and not battle.pending_impact_applied
                and self.attack_elapsed(now) >= impact_time):
            battle.apply_pending_impact()
            pending = battle.pending_skill
            cells = battle.last_cast.cells if pending.skill.effect is Effect.RANDOM_MARK else pending.cells
            self.attack_effects.play(battle, now, cells=cells)
            self._attack_started = now - impact_time
            if character_id == "assassin":
                self._attack_paused_at = now
            self._sync_combat(battle, real_now)
        if self._attack_paused_at is not None and not self._showing_impact(now):
            self._attack_started += now - self._attack_paused_at
            self._attack_paused_at = None
        if self.attack_elapsed(now) + 1e-8 >= self._attack_duration(battle):
            if not battle.pending_impact_applied:
                self.attack_effects.play(battle, now)
            battle.resolve_pending_skill()
            self._sync_combat(battle, real_now)

    def update_combat(self, battle: Prototype) -> None:
        real_now = monotonic()
        now = self._sync_combat(battle, real_now)
        if battle.pending_skill is not None:
            self._update_attack(battle, now, real_now)
        if battle.pending_box_step is not None:
            self.sounds.update_box(battle, now - self.box_effects.started)
            self.box_effects.update(battle, now)
            self._sync_combat(battle, real_now)
        if battle.final_opening_pending and self.arena.opening_finished(real_now):
            battle.complete_final_opening()
            self._sync_combat(battle, real_now)

    def _showing_impact(self, now: float) -> bool:
        if self.box_effects.step is not None:
            return True
        if self.character_animations.playing_one_shot(now) or self.attack_effects.playing(now):
            return True
        cast = self._shown_cast
        if cast is None:
            return False
        duration = self.hit_feedback_seconds if cast.hits else self.cast_flash_seconds
        return now - self._cast_started < duration

    def combat_animating(self, battle: Prototype) -> bool:
        now = self._sync_combat(battle, monotonic())
        return battle.pending_skill is not None or battle.pending_box_step is not None or self._showing_impact(now)

    def piece_offset(self, piece: Piece, now: float) -> tuple[int, int]:
        if self._retreat_motion is not None and self._retreat_motion.piece_id == piece.identifier:
            return self._retreat_motion.offset(now, piece.position, self.cell_center)
        return 0, 0

    @classmethod
    def cell_at_pixel(cls, x: int, screen_y: int) -> tuple[int, int] | None:
        """SDL 왼쪽 위 원점 입력을 보드 왼쪽 위 원점 좌표로 바꾼다."""
        canvas_y = cls.height - 1 - screen_y
        row = next((i for i, (bottom, top) in enumerate(ROWS) if bottom <= canvas_y < top), None)
        if row is None:
            return None
        return next(((column, row) for column, (left, right) in enumerate(ROW_COLUMNS[row])
                     if left <= x < right), None)

    @classmethod
    def cell_center(cls, cell: tuple[int, int]) -> tuple[int, int]:
        left, bottom, right, top = cls.cell_bounds(cell)
        return (left + right) // 2, (bottom + top) // 2

    @staticmethod
    def rectangle(bounds, color, filled=True, alpha=255):
        if alpha == 255:
            pico2d.draw_rectangle(*bounds, *color, filled=filled)
            return
        blend = c_int()
        pico2d.SDL_GetRenderDrawBlendMode(pico2d.renderer, byref(blend))
        pico2d.SDL_SetRenderDrawBlendMode(pico2d.renderer, pico2d.SDL_BLENDMODE_BLEND)
        pico2d.draw_rectangle(*bounds, *color, alpha, filled=filled)
        pico2d.SDL_SetRenderDrawBlendMode(pico2d.renderer, blend.value)

    def dim(self) -> None:
        blend = c_int()
        pico2d.SDL_GetRenderDrawBlendMode(pico2d.renderer, byref(blend))
        pico2d.SDL_SetRenderDrawBlendMode(pico2d.renderer, pico2d.SDL_BLENDMODE_BLEND)
        pico2d.draw_rectangle(0, 0, self.width - 1, self.height - 1, 8, 12, 20, 172, filled=True)
        pico2d.SDL_SetRenderDrawBlendMode(pico2d.renderer, blend.value)

    def label(self, x, y, text, size=16, color=None):
        self.fonts[size].draw(x, y, text, color or self.text)

    def centered_label(self, x, y, text, size=16, color=None):
        width = c_int()
        pico2d.TTF_SizeUTF8(self.fonts[size].font, text.encode("utf-8"), byref(width), None)
        self.label(x - width.value // 2, y, text, size, color)

    def grayscale_image(self, path):
        if path not in self.grayscale_portraits:
            self.grayscale_portraits[path] = load_grayscale_portrait(self.resource_dir / path)
        return self.grayscale_portraits[path]

    def portrait(self, character, x, y, max_width, max_height, grayscale=False, mirrored=False):
        path = Path(character.image_name).with_name("portrait.png")
        image = self.grayscale_image(path) if grayscale else self.portraits[path]
        scale = min(max_width / image.w, max_height / image.h)
        if mirrored:
            image.composite_draw(0, "h", x, y, image.w * scale, image.h * scale)
        else:
            image.draw(x, y, image.w * scale, image.h * scale)

    def team_color(self, team):
        return self.blue if team is Team.BLUE else self.red

    def draw_arena(self) -> None:
        self.arena.draw(self.game, monotonic(), self.width, self.height)

    def draw_scene(self, header_bottom=932, footer_top=240) -> None:
        now = self._sync_combat(self.game, monotonic())
        camera = self.death_presentation.camera(now)
        target = pico2d.SDL_GetRenderTarget(pico2d.renderer)
        if camera is not None:
            if self._scene_image is None:
                texture = pico2d.SDL_CreateTexture(pico2d.renderer, pico2d.SDL_PIXELFORMAT_RGBA8888,
                                                  pico2d.SDL_TEXTUREACCESS_TARGET, self.width, self.height)
                if not texture:
                    raise OSError("사망 카메라의 화면 텍스처를 만들 수 없습니다.")
                self._scene_image = pico2d.Image(texture)
            if pico2d.SDL_SetRenderTarget(pico2d.renderer, self._scene_image.texture) < 0:
                raise OSError("사망 카메라의 화면으로 전환할 수 없습니다.")
        try:
            self.draw_arena()
            self.shade_arena_hud(header_bottom, footer_top)
            self.draw_board()
        finally:
            if camera is not None:
                pico2d.SDL_SetRenderTarget(pico2d.renderer, target)
        if camera is not None:
            cells, zoom = camera
            centers = tuple(self.cell_center(cell) for cell in cells)
            x = sum(c[0] for c in centers) / len(centers)
            y = sum(c[1] + 40 for c in centers) / len(centers)
            width, height = round(self.width / zoom), round(self.height / zoom)
            left = max(0, min(self.width - width, round(x * (1 - 1 / zoom))))
            bottom = max(0, min(self.height - height, round(y * (1 - 1 / zoom))))
            self._scene_image.clip_draw(left, bottom, width, height,
                                         self.width // 2, self.height // 2, self.width, self.height)

    def shade_arena_hud(self, header_bottom: int, footer_top: int) -> None:
        self.rectangle((0, header_bottom, self.width - 1, self.height - 1), self.background, alpha=112)
        self.rectangle((0, 0, self.width - 1, footer_top), self.background, alpha=132)

    def panel(self, bounds, accent=None, *, selected=False, enabled=True, button=False):
        ArenaTheme.panel(self, bounds, accent, selected=selected, enabled=enabled, button=button)

    def draw_health_bar(self, piece: Piece, x: int, y: int, width: int, height: int) -> None:
        top = y + height - 1
        self.rectangle((x, y, x + width - 1, top), (12, 18, 24))
        filled = max(0, min(width, round(width * piece.current_hp / piece.max_hp)))
        if filled:
            self.rectangle((x, y, x + filled - 1, top), self.team_color(piece.team))
            self.rectangle((x, top - 3, x + filled - 1, top), self.text, alpha=55)
        self.rectangle((x - 1, y - 1, x + width, top + 1), ArenaTheme.rim, False)
        for segment in range(1, 5):
            at = x + width * segment // 5
            self.rectangle((at, y, at, top), (20, 35, 33), alpha=100)

    def draw(self, ai_difficulty: str | None = None) -> None:
        animating = self.combat_animating(self.game)
        pending = self.game.pending_skill
        opening = self.arena.waiting(self.game, monotonic())
        holding_turn = opening or (animating and pending is None)
        announcing = not opening and not animating and self.initiative_revealing(self.game)
        revealing = not holding_turn and not animating and not announcing and self.card_revealing(self.game)
        self.draw_scene()
        self.draw_health_and_round(show_initiative=not opening and not animating and not announcing)
        if not holding_turn:
            self.draw_turn_order()
        if not holding_turn:
            self.draw_details()
        if not animating and not opening:
            if ai_difficulty is not None:
                self.draw_ai_actions(ai_difficulty)
            else:
                self.draw_actions(announcing or revealing)
        action_text = f"{pending.skill.name} · 발동 중" if pending else "" if holding_turn else None
        self.draw_footer(revealing, action_text)
        self.draw_combat_notice()
        if not holding_turn:
            self.draw_passive_icon(self.game.current)
        self.draw_action_button(self.help_button, "?", self.blue, 26)
        if announcing:
            self.dice_view.draw_announcement(self)
        elif not holding_turn and not animating and self.game.revival_pending is not None:
            self.draw_revival_choices()
        elif revealing:
            self.draw_card_reveal()

    def draw_health_and_round(self, show_initiative: bool) -> None:
        self.panel((78, 925, 600, 1068), self.blue)
        self.panel((1318, 925, 1842, 1068), self.red)
        self.panel((726, 930, 1192, 1068), self.accent)
        center = self.width // 2
        final = self.game.final_battle
        if final is None:
            self.centered_label(center, 1010, "라운드", 22, self.muted)
            self.centered_label(center, 971, f"{self.game.turns.round:02}", 46, self.accent)
        else:
            title = "최종전 · 서든데스" if final.sudden_death else "최종전 · 경계 해제"
            self.centered_label(center, 1010, title, 22, self.accent)
            self.centered_label(center, 971, f"{final.round:02}", 46, self.accent)
        initiative = self.game.initiative
        if initiative is not None and show_initiative:
            blue, red = initiative.values
            for offset, team, value in ((-125, Team.BLUE, blue), (125, Team.RED, red)):
                self.dice_view.draw_face(center + offset, 983, 48, value)
                self.centered_label(center + offset, 946, team.value, 14, self.team_color(team))
            first = initiative.first_team
            self.centered_label(center, 940, f"{first.value} 선공", 16, self.team_color(first))
        team_left = {Team.BLUE: self.hud_x, Team.RED: self.width - self.hud_x - 480}
        team_slots = {team: 0 for team in Team}
        for piece in self.game.board.pieces:
            left = team_left[piece.team]
            y = 1040 - team_slots[piece.team] * 31
            team_slots[piece.team] += 1
            label_color = self.team_color(piece.team) if piece.current_hp else self.muted
            self.label(left, y, f"{piece.identifier}  {piece.name}", 18, label_color)
            self.draw_health_bar(piece, left + 156, y - 9, 205, 18)
            self.label(left + 374, y, f"{piece.current_hp} / {piece.max_hp}", 16, label_color)

    def draw_turn_order(self) -> None:
        now = monotonic()
        order = self.game.turns.upcoming
        identifiers = tuple(piece.identifier for piece in order)
        if identifiers != self._stack_order:
            previous_slots = {}
            if set(identifiers) == set(self._stack_order):
                previous_slots = {identifier: index for index, identifier in enumerate(self._stack_order)}
            self._stack_from = tuple(previous_slots.get(key, index) for index, key in enumerate(identifiers))
            self._stack_order = identifiers
            self._stack_started = now
        if self.game.last_stun_skips is not self._shown_stun_skips:
            self._shown_stun_skips = self.game.last_stun_skips
            for piece in self._shown_stun_skips:
                self._stun_visible_until[piece.identifier] = now + 1.2

        progress = min(1.0, (now - self._stack_started) / 0.24)
        remaining = 0 if self.game.is_over else (1 - progress) ** 2
        x = self.width - 99
        step, first_y = 77, 802
        rail = (x - 65, first_y - step * (len(order) - 1) - 44, x + 65, 906)
        self.panel(rail)
        self.centered_label(x, 877, "행동 순서", 16, self.accent)
        # 뒤로 옮긴 초상화를 먼저 그려 아직 위로 이동 중인 기물과 겹치지 않게 한다.
        slots = sorted(range(len(order)), key=lambda index: self._stack_from[index] >= index)
        for index in slots:
            piece = order[index]
            start = self._stack_from[index]
            y = first_y - step * index
            if start >= index:
                y -= round(step * (start - index) * remaining)
            portrait_x = x + round(12 * remaining) if start < index else x
            active = piece is self.game.current and not self.game.is_over
            alive = piece.current_hp > 0
            if active:
                self._stun_visible_until.pop(piece.identifier, None)
            stunned = alive and (piece.stunned or now < self._stun_visible_until.get(piece.identifier, 0))
            self.draw_turn_portrait(piece, portrait_x, y, active, stunned, alive)

    def draw_turn_portrait(self, piece, x, y, active, stunned, alive) -> None:
        bounds = (x - 42, y - 33, x + 42, y + 33)
        color = self.team_color(piece.team)
        self.panel(bounds, color, selected=active)
        if active:
            self.rectangle((x - 47, y - 37, x + 47, y + 37), self.accent, False)
        self.portrait(piece, x, y + 5, 68, 51, grayscale=stunned or not alive)
        if stunned:
            for offset in range(-1, 2):
                pico2d.draw_line(x - 28, y + 25 + offset, x + 28, y - 20 + offset, 247, 61, 69)
        self.centered_label(x, y - 24, piece.identifier if alive else "처치", 14,
                            color if alive else self.muted)

    def draw_board(self, board=None, current=None, legal=(), area_action="이동") -> None:
        battle = self.game if board is None else None
        attack = ()
        pending = None
        attack_age = 0.0
        cast = None
        age = 0.0
        real_now = monotonic()
        now = real_now
        if battle is not None:
            board = battle.board
            now = self._sync_combat(battle, real_now)
            pending = battle.pending_skill
            attack_age = self.attack_elapsed(now)
            if not battle.is_over and not self._showing_impact(now) and not self.arena.waiting(battle, real_now):
                current = battle.current
            legal = battle.legal_moves if battle.move_preview else ()
            attack = pending.cells if pending else battle.skill_preview
            age = now - self._cast_started
            if age < self.hit_feedback_seconds:
                cast = self._shown_cast
            self.warrior_aura.draw_floor(board, self.cell_bounds, self.rectangle,
                                        boundary_open=board.boundary_open and not battle.final_opening_pending)
        for cell in legal:
            x, y = self.cell_center(cell)
            self.draw_cell_fill(cell, (37, 75, 77), (94, 177, 166))
            self.centered_label(x, y, "·", 32, (145, 222, 202))
        for cell in attack:
            self.draw_cell_fill(cell, (30, 80, 126), self.blue)
        if cast is not None and age < self.cast_flash_seconds:
            for cell in cast.cells:
                self.draw_cell_fill(cell, (43, 104, 147), self.blue)
            for hit in cast.hits:
                self.draw_cell_fill(hit.cell, (127, 54, 56), self.red)
        if self.hover is not None:
            color = (145, 222, 202) if self.hover in legal else self.muted
            self.rectangle(self.cell_bounds(self.hover, 3), color, False)
        # 열 표시는 큰 기물의 머리에 가려지지 않도록 보드 아래에 둔다.
        column_label_y = ROWS[-1][0] - 12
        for column in range(8):
            x, _ = self.cell_center((column, 3))
            self.rectangle((x - 10, column_label_y - 9, x + 10, column_label_y + 9), self.background, alpha=210)
            self.centered_label(x, column_label_y, chr(ord("A") + column), 14, self.text)
        for row in range(4):
            x, y = ROW_COLUMNS[row][0][0] - 16, self.cell_center((0, row))[1]
            self.rectangle((x - 9, y - 9, x + 9, y + 9), self.background, alpha=210)
            self.centered_label(x, y, str(row + 1), 14, self.text)
        if current is not None:
            self.rectangle(self.cell_bounds(current.position, 3), self.accent, False)
        hit_ids = set()
        if cast is not None and age < self.cast_flash_seconds:
            hit_ids = {hit.piece_id for hit in cast.hits if hit.damage > 0}
        flash_channel = round(65 + 190 * min(1.0, age / self.cast_flash_seconds))
        if battle is not None:
            self.warrior_aura.draw(board, now, self.cell_bounds,
                                  boundary_open=board.boundary_open and not battle.final_opening_pending)
            self.hero_effects.draw_behind(now, self.cell_bounds)
        # 앞줄 기물이 윗줄 타일까지 올라오면 앞줄을 나중에 그려 깊이를 표현한다.
        for piece in sorted(board.pieces, key=lambda piece: piece.position[1]):
            x, _ = self.cell_center(piece.position)
            _, bottom, _, _ = self.cell_bounds(piece.position)
            foot_y = bottom + PIECE_FOOT_INSET
            offset_x, offset_y = self.piece_offset(piece, now) if battle is not None else (0, 0)
            x += offset_x
            foot_y += offset_y
            attacking = pending is not None and piece is battle.current
            taking_damage = piece.identifier in hit_ids
            shake = int(5 * sin(age * 65 * ATTACK_SPEED)) if taking_damage else 0
            tint_channel = flash_channel if taking_damage else 255
            if battle is not None:
                if attacking:
                    animated = self.character_animations.draw_attack(
                        piece, x, foot_y, PIECE_HEIGHT, pending.slot, attack_age,
                    )
                else:
                    # 피격 시트가 없는 기물도 기존 흔들림 효과를 적용한다.
                    animated = self.character_animations.draw(
                        piece, x, foot_y, PIECE_HEIGHT, now, shake, tint_channel,
                    )
                if animated:
                    continue
            if piece.current_hp == 0 and not taking_damage:
                continue
            motion = 0
            if attacking:
                progress = min(1.0, attack_age / self._attack_duration(battle))
                motion = round((26 if pending.hero_skill else 18) * sin(pi * progress))
            mirrored = piece.facing < 0
            placement = self.sprite_layouts[piece.image_name].placement(
                x + shake + piece.facing * motion, foot_y + motion // 4, PIECE_HEIGHT, mirrored,
            )
            image = self.images[piece.image_name]
            with damage_tint(image, tint_channel):
                image.composite_draw(0, "h" if mirrored else "", *placement)
        if battle is not None:
            self.warrior_aura.draw(board, now, self.cell_bounds, front=True,
                                  boundary_open=board.boundary_open and not battle.final_opening_pending)
            self.attack_effects.draw(now, self.cell_bounds)
            self.hero_effects.draw(now, self.cell_bounds)
            self.box_effects.draw(battle, now, self.cell_bounds)
            for box in battle.boxes:
                if box.owner.current_hp > 0 and box.ready:
                    _, _, right, top = self.cell_bounds(box.cell)
                    self.centered_label(right - 18, top - 15, str(box.damage), 16, self.accent)
        for piece in board.living_pieces:
            left, bottom, right, top = self.cell_bounds(piece.position)
            offset_x, offset_y = self.piece_offset(piece, now) if battle is not None else (0, 0)
            left, right = left + offset_x, right + offset_x
            bottom, top = bottom + offset_y, top + offset_y
            name = f"{piece.identifier} {piece.name}"
            if board.boundary_open:
                name += "  →" if piece.facing > 0 else "  ←"
            self.rectangle((left + 3, bottom + 2, right - 3, bottom + 20), self.background, alpha=222)
            self.centered_label((left + right) // 2, bottom + 11, name, 16, self.team_color(piece.team))
            if battle is not None and piece is current:
                self.centered_label(left + 12, top - 13 + int(3 * sin(now * tau / 0.8)), "▼", 18, self.accent)
            if battle is not None and piece.stunned:
                self.rectangle((left + 4, top - 26, left + 44, top - 6), (48, 39, 29))
                self.label(left + 9, top - 16, "기절", 16, self.accent)
        if battle is not None:
            executed_ids = {hit.piece_id for hit in cast.hits if hit.mark_executed} if cast else set()
            for piece in board.pieces:
                _, bottom, right, _ = self.cell_bounds(piece.position)
                offset_x, offset_y = self.piece_offset(piece, now)
                self.assassin_marks.draw(piece, right - 36 + offset_x, bottom + 56 + offset_y,
                                         executed=piece.identifier in executed_ids)
        if battle is not None and pending is None:
            for cell, percent in battle.mage_preview:
                left, _, right, top = self.cell_bounds(cell)
                self.rectangle((left + 3, top - 24, right - 3, top - 2), (23, 39, 58))
                self.centered_label((left + right) // 2, top - 13, f"+{percent}% 추가 피해", 14, self.accent)
        if cast is not None:
            for hit in cast.hits:
                x, y = self.cell_center(hit.cell)
                y += 8 + int(32 * age)
                self.centered_label(x + 1, y - 1, f"-{hit.damage}", 26, (23, 14, 20))
                self.centered_label(x, y, f"-{hit.damage}", 26, (255, 180, 157))
        if battle is None:
            columns = ROW_COLUMNS[-1]
            self.centered_label((columns[0][0] + columns[3][1]) // 2, ROWS[-1][0] - 35,
                                f"청팀 {area_action} 영역", 14, self.text)
            self.centered_label((columns[4][0] + columns[-1][1]) // 2, ROWS[-1][0] - 35,
                                f"홍팀 {area_action} 영역", 14, self.text)

    @staticmethod
    def cell_bounds(cell, inset=0):
        column, row = cell
        left, right = ROW_COLUMNS[row][column]
        bottom, top = ROWS[row]
        return left + inset, bottom + inset, right - inset, top - inset

    def draw_cell_fill(self, cell, color, border) -> None:
        bounds = self.cell_bounds(cell, 5)
        self.rectangle(bounds, color, alpha=155)
        self.rectangle(bounds, border, False)

    @staticmethod
    def skill_bounds(slot: int) -> tuple[int, int, int, int]:
        left = 460 + slot * 346
        return left, 89, left + 328, 228

    def action_panel_progress(self, battle: Prototype) -> float:
        now = monotonic()
        mode = battle.action_mode
        if mode is not self._shown_action_mode:
            self._shown_action_mode = mode
            self._action_changed_at = now
        if self._action_changed_at is None:
            return 1.0
        return min(1.0, (now - self._action_changed_at) / 0.16)

    def draw_actions(self, revealing: bool) -> None:
        if self.game.is_over:
            self.draw_action_button(self.restart_button, "다시 시작", self.blue, 32)
            return
        progress = self.action_panel_progress(self.game)
        mode = self.game.action_mode
        self.panel(self.action_panel)
        if mode is None:
            self.draw_action_button(self.attack_button, "공격", self.blue, 32)
            self.draw_action_button(self.move_button, "이동", (94, 177, 166), 32,
                                    bool(self.game.legal_moves) and not self.game.redraw_pending)
            self.centered_label(772, 116, "범위 확인 후 스킬 사용", 16, self.muted)
            self.centered_label(1414, 116, "초록 칸을 눌러 이동", 16, self.muted)
            if self.game.card_draw is not None:
                image = self.card_back if revealing else self.card_faces[self.game.card_draw.suit]
                image.draw(*self.menu_card)
        else:
            if mode is ActionMode.ATTACK:
                self.draw_skills(revealing)
            else:
                self.label(486, 170, "이동", 26)
                self.label(486, 131, "보드에서 표시된 칸을 클릭하세요.", 20, self.muted)
            self.draw_action_button(self.action_back_button, "뒤로가기", self.muted, 22)

        if progress < 1:
            left, bottom, right, top = self.action_panel
            self.rectangle((left + 1, bottom + 1, right - 1, top - 1 - int((top - bottom - 2) * progress)),
                           self.background)

    def draw_ai_actions(self, difficulty: str) -> None:
        left, bottom, right, top = self.action_panel
        center = (left + right) // 2
        self.panel(self.action_panel, self.red)
        self.centered_label(center, top - 45, f"홍팀 AI · {difficulty}", 26, self.red)
        status = self.game.message
        if self.game.selected_skill is not None:
            status = f"{self.game.skills[self.game.selected_skill].name} 준비"
        elif self.game.move_preview:
            status = "이동 준비"
        self.centered_label(center, bottom + 46, status, 18, self.muted)

    def draw_action_button(self, bounds, title, border, size, enabled=True) -> None:
        ArenaTheme.button(self, bounds, title, border, size, enabled)

    def draw_skills(self, revealing: bool = False) -> None:
        if not self.game.skills:
            self.label(486, 159, "사용할 수 있는 액티브 스킬이 없습니다.", 20, self.muted)
            return
        for slot, skill in enumerate(self.game.skills):
            bounds = self.skill_bounds(slot)
            x = bounds[0] + 14
            selected = self.game.selected_skill == slot
            unavailable = self.game.skill_unavailable(slot)
            self.panel(bounds, self.accent if slot == 2 else self.blue, selected=selected, enabled=unavailable is None)
            self.rectangle((x, 176, bounds[2] - 14, 177), ArenaTheme.rim)
            draw = self.game.card_draw if slot == 0 else None
            if draw is not None:
                self.draw_card_skill(bounds, draw.suit, skill, revealing, unavailable)
                continue
            self.label(x, 193, skill.name, 22, self.muted if unavailable else self.text)
            if skill.damage:
                self.label(bounds[2] - 93, 193, f"피해 {skill.damage}", 16, self.muted)
            self.label(x, 156, skill.effect.value, 18)
            status = unavailable or ("다시 클릭하여 발동" if selected else "클릭하여 범위 표시")
            if slot == 2 and unavailable is None and not selected:
                status = "영웅 스킬 · 클릭하여 범위 표시"
            self.label(x, 118, status, 16, self.blue if selected else self.muted)

    def draw_card_skill(self, bounds, suit, skill, revealing, unavailable) -> None:
        card_x, card_y, card_width, card_height = self.skill_card
        x = bounds[0] + 96
        image = self.card_back if revealing else self.card_faces[suit]
        image.draw(card_x, card_y, card_width, card_height)
        self.label(x, 198, "카드 던지기", 20)
        if revealing:
            self.label(x, 153, "카드 공개 중", 16, self.muted)
            return
        self.label(x, 174, f"{suit.label} A", 16, self.accent)
        if suit is Suit.HEART:
            detail = f"자신 10% 회복 · 피해 {skill.damage}" if self.game.current.hero else "인접 아군 HP 10% 회복"
        elif suit is Suit.CLUB:
            detail = "내 진영 빈 칸 이동" if self.game.current.hero else "아군과 위치 교환"
        else:
            detail = f"피해 {skill.damage}" + (" · 기절" if suit is Suit.DIAMOND else " · 2칸")
        self.label(x, 148, detail, 16)
        status = unavailable or "클릭하여 범위 표시"
        if self.game.card_target_pending:
            status = "파란 칸에서 대상 선택"
        elif self.game.selected_skill == 0:
            status = "다시 클릭하여 발동"
        self.label(x, 120, status, 16, self.blue if self.game.selected_skill == 0 else self.muted)

    @property
    def skill_card(self):
        return self.skill_bounds(0)[0] + 48, 159, 65, 91

    def draw_card_reveal(self) -> None:
        progress = min(1.0, (monotonic() - self._draw_started) / self.card_reveal_seconds)
        columns = ROW_COLUMNS[1]
        x = (columns[3][1] + columns[4][0]) // 2
        y = (ROWS[0][1] + ROWS[-1][0]) // 2 + 46 * min(1.0, progress / 0.28)
        width, height = 128.0, 179.0
        if progress > 0.67:
            slide = min(1.0, (progress - 0.67) / 0.33)
            slide = slide * slide * (3 - 2 * slide)
            target = self.skill_card if self.game.action_mode is ActionMode.ATTACK else self.menu_card
            target_x, target_y, target_width, target_height = target
            x += (target_x - x) * slide
            y += (target_y - y) * slide
            width += (target_width - width) * slide
            height += (target_height - height) * slide
        turn = max(0.0, min(1.0, (progress - 0.25) / 0.31))
        face = self.card_faces[self._shown_draw.suit] if turn >= 0.5 else self.card_back
        face.draw(round(x), round(y), max(2, round(width * abs(cos(pi * turn)))), round(height))

    def draw_details(self) -> None:
        self.panel((24, 47, 444, 253))
        if self.game.is_over:
            blue = sum(piece.team is Team.BLUE for piece in self.game.board.living_pieces)
            red = len(self.game.board.living_pieces) - blue
            self.label(460, 166, self.game.result_label, 46, self.accent)
            self.label(460, 112, f"생존 기물  청팀 {blue}기 · 홍팀 {red}기", 20, self.muted)
            return
        piece = self.game.current
        x = 228
        title = "영웅화 기물" if piece.hero else "현재 기물"
        self.label(x, 230, title, 16, self.muted)
        self.label(x, 196, f"{piece.identifier}  {piece.name}", 26, self.team_color(piece.team))
        if piece.character_id == "assassin" or self.game.final_battle:
            self.label(x, 67, "정면 →" if piece.facing > 0 else "정면 ←", 16, self.muted)
        pico2d.draw_circle(124, 144, 76, *self.background, filled=True)
        pico2d.draw_circle(124, 144, 77, *self.accent, filled=False)
        pico2d.draw_circle(124, 144, 73, *self.team_color(piece.team), filled=False)
        self.portrait(piece, 124, 144, 139, 148)
        self.label(x, 160, f"{piece.job.value} / {self.movement_labels[piece.job]}", 18)
        self.label(x, 138, f"{self.game.cell_name(piece.position)} / 이동 가능 {len(self.game.legal_moves)}칸",
                   16, self.muted)

    def draw_passive_icon(self, piece: Piece) -> None:
        lines = DESCRIPTIONS.get(piece.character_id)
        if not lines or self.game.is_over:
            return
        color = (213, 176, 246) if not piece.passive_used or piece.shield else self.muted
        self.panel(self.passive_icon, color, button=True)
        self.centered_label(286, 107, "◆ 패시브", 16, color)
        if self.passive_hovered:
            left, bottom = 228, 238
            status = "보호막 활성" if piece.shield else ("이번 경기에서 사용함" if piece.passive_used else "")
            rows = (*lines, status) if status else lines
            top = bottom + 16 + 24 * len(rows)
            bounds = (left, bottom, left + 338, top)
            self.panel(bounds, color)
            for i, line in enumerate(rows):
                self.label(left + 14, top - 20 - i * 24, line, 16, color if line == status else self.text)

    def draw_combat_notice(self) -> None:
        if self.game is not self._notice_battle:
            self._notice_battle = self.game
            self._notice_index, self._notice_until = -1, 0.0
        now = monotonic()
        messages = self.game.combat_notices
        if now >= self._notice_until and self._notice_index + 1 < len(messages):
            self._notice_index += 1
            self._notice_until = now + 2.2
        if now < self._notice_until:
            self.panel((616, 246, 1516, 284), self.accent)
            kind, text = messages[self._notice_index]
            self.label(632, 265, f"{kind}  {text}", 18, (236, 202, 255))

    @staticmethod
    def revival_card_bounds(slot: int) -> tuple[int, int, int, int]:
        left = 603 + slot * 158
        return left, 465, left + 140, 638

    def draw_revival_choices(self) -> None:
        piece = self.game.revival_pending
        bounds = (580, 442, 1240, 706)
        self.panel(bounds, self.accent)
        self.label(603, 673, f"{piece.identifier} {piece.name} 부활 · 사용할 카드를 고르세요.", 22)
        for slot, suit in enumerate(Suit):
            left, bottom, right, top = self.revival_card_bounds(slot)
            card_bounds = (left, bottom, right, top)
            self.panel(card_bounds, self.accent)
            self.card_faces[suit].draw((left + right) // 2, 565, 80, 112)
            self.centered_label((left + right) // 2, 489, f"{suit.label} A", 18, self.accent)

    def draw_footer(self, revealing: bool = False, action_text: str | None = None) -> None:
        self.panel((450, 10, 1730, 78))
        color = self.red if self.game.failed and not revealing else self.text
        message = "카드를 뽑습니다." if revealing else self.game.message
        if action_text is not None:
            message = action_text
        self.label(460, 60, message, 18, color)
        if self.game.history:
            self.label(460, 30, self.game.history[0], 16, self.muted)
        self.label(39, 25, "Esc  설정", 14, self.muted)
