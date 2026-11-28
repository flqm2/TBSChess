"""선택·배치 화면과 입력 영역. 실제 선택/배치 유효성은 컨트롤러가 판정한다."""

from game_clock import now as monotonic

from battle_view import BattleView
from battle_help import BattleHelp
from cards import Suit
from character_data import CHARACTERS
from character_guide import CharacterGuideView
from game_controller import GameController, Stage
from piece import Team
from prototype import ActionMode, Prototype
from tutorial_view import TutorialOverlay
from pause_menu import PauseMenu
from pico2d import pico2d


class GameView(BattleView):
    roster_confirm_button = (1360, 338, 1684, 399)
    deployment_confirm_button = (1360, 187, 1726, 249)
    back_button = (1360, 110, 1726, 172)
    menu_back_button = (1690, 993, 1836, 1050)
    difficulty_back_button = (760, 190, 1160, 250)

    def __init__(self, controller: GameController, *, music=None):
        super().__init__()
        self.controller = controller
        self.pause_menu = PauseMenu(music)
        self.help_overlay: BattleHelp | None = None
        self.character_guide: CharacterGuideView | None = None
        self._selection_pieces = tuple(character.create_piece(Team.BLUE, i, (0, 0))
                                       for i, character in enumerate(CHARACTERS, 1))
        self._selection_started: dict[str, float] = {}

    @staticmethod
    def menu_button_bounds(index):
        left = 230 + index * 500
        return left, 350, left + 460, 650

    def go_back(self) -> bool:
        if self.controller.tutorial is not None:
            self.play_sound("ui_click")
            self.controller.finish_tutorial()
            TutorialOverlay.reset_view(self)
            return True
        if self.controller.stage in (Stage.DIFFICULTY, Stage.GUIDE, Stage.SELECTION):
            self.play_sound("ui_click")
            self.controller.back_to_menu()
            return True
        if self.controller.stage is Stage.DEPLOYMENT:
            self.play_sound("ui_click")
            self.controller.back_to_selection()
            return True
        return False

    def return_to_title(self) -> None:
        self.pause_menu.close()
        self.controller.return_to_title()
        self.game = self.help_overlay = self.hover = None
        self.passive_hovered = False
        self._selection_started.clear()
        self._stack_order = self._stack_from = self._shown_stun_skips = ()
        self._stun_visible_until.clear()
        self._combat_battle = self._shown_attack = self._shown_cast = None
        self._notice_battle = None
        self.hero_effects.cast = self.attack_effects.playback = self.box_effects.step = None
        if getattr(pico2d, "audio_on", False):
            pico2d.Mix_HaltChannel(-1)

    @staticmethod
    def character_bounds(index):
        x = 94 + (index % 3) * 398
        y = 539 - (index // 3) * 350
        return x, y, x + 376, y + 328

    @staticmethod
    def deployment_slot_bounds(index):
        x = 94 + index * 409
        return x, 933, x + 392, 977

    @classmethod
    def hit(cls, bounds, x, screen_y):
        left, bottom, right, top = bounds
        return left <= x <= right and bottom <= cls.height - 1 - screen_y <= top

    def button_hit(self, bounds, x, screen_y):
        if not self.hit(bounds, x, screen_y):
            return False
        self.play_sound("ui_click")
        return True

    @property
    def ai_turn(self) -> bool:
        if self.controller.tutorial is not None:
            return False
        ai, battle = self.controller.ai, self.controller.battle
        return ai is not None and battle is not None and ai.owns_turn(battle)

    def update(self) -> None:
        if self.pause_menu.visible:
            return
        if self.help_overlay is not None:
            return
        tutorial = self.controller.tutorial
        if tutorial is not None and tutorial.modal:
            return
        if self.controller.stage is Stage.GUIDE:
            self.guide.update()
            return
        if self.controller.stage is Stage.MOVEMENT:
            battle = self.controller.battle
            self.update_combat(battle)
            busy = self.combat_animating(battle) or self.initiative_revealing(battle) or self.card_revealing(battle)
            if tutorial is not None:
                tutorial.observe(busy=busy)
                return
            if busy:
                return
            if battle.redraw_pending and not battle.card_target_pending:
                battle.resolve_redraw()
            elif self.controller.ai is not None:
                self.controller.ai.update(battle, monotonic())

    def click(self, x, screen_y) -> None:
        if self.pause_menu.visible:
            self.pause_menu.click(self, x, screen_y)
            return
        controller = self.controller
        tutorial = controller.tutorial
        if tutorial is not None and self.help_overlay is None:
            if TutorialOverlay.click(self, tutorial, x, screen_y):
                return
        if controller.stage is Stage.MENU:
            if self.button_hit(self.menu_button_bounds(0), x, screen_y):
                controller.open_difficulty()
            elif self.button_hit(self.menu_button_bounds(1), x, screen_y):
                controller.open_guide()
            elif self.button_hit(self.menu_button_bounds(2), x, screen_y):
                controller.start_tutorial()
            return
        if controller.stage is Stage.DIFFICULTY:
            if self.button_hit(self.menu_button_bounds(1), x, screen_y):
                controller.choose_difficulty("normal")
            elif self.button_hit(self.difficulty_back_button, x, screen_y):
                controller.back_to_menu()
            return
        if controller.stage is Stage.GUIDE:
            if self.button_hit(CharacterGuideView.back_button, x, screen_y):
                controller.back_to_menu()
            else:
                self.guide.click(x, screen_y)
            return
        if controller.stage is Stage.MOVEMENT:
            battle = controller.battle
            if self.combat_animating(battle) or self.initiative_revealing(battle):
                return
            if self.help_overlay is not None:
                if self.button_hit(self.help_overlay.close_button, x, screen_y):
                    self.help_overlay = None
                else:
                    self.help_overlay.select_at(x, self.height - 1 - screen_y)
                return
            if self.button_hit(self.help_button, x, screen_y):
                self.help_overlay = BattleHelp(battle.board, battle.current, self.width, self.height)
                self.hover = None
                self.passive_hovered = False
                return
            if tutorial is not None and not tutorial.practice:
                return
            if battle.is_over:
                if self.button_hit(self.restart_button, x, screen_y) and controller.restart():
                    self.game = None
                    self.hover = None
                    self.passive_hovered = False
                    self._selection_started.clear()
                    self._stack_order = self._stack_from = self._shown_stun_skips = ()
                    self._stun_visible_until.clear()
                return
            if battle.revival_pending is not None:
                if self.controller.ai is not None and battle.revival_pending.team is Team.RED:
                    return
                for slot, suit in enumerate(Suit):
                    if self.button_hit(self.revival_card_bounds(slot), x, screen_y):
                        battle.choose_revival_card(suit)
                        break
                return
            if self.ai_turn or self.card_revealing(battle):
                return
            if self.action_panel_progress(battle) < 1:
                return
            cell = self.cell_at_pixel(x, screen_y)
            if battle.action_mode is None:
                if (tutorial is None or tutorial.step != "move") and self.button_hit(self.attack_button, x, screen_y):
                    battle.open_attack()
                elif (tutorial is None or tutorial.step == "move") and self.button_hit(self.move_button, x, screen_y):
                    battle.open_movement()
                return
            if self.button_hit(self.action_back_button, x, screen_y):
                battle.back_to_actions()
                return
            if battle.action_mode is ActionMode.ATTACK:
                if battle.card_target_pending and cell is not None:
                    battle.choose_card_target(cell)
                    return
                for slot in range(len(battle.skills)):
                    if (tutorial is None or tutorial.allowed_skill(slot)) and self.button_hit(self.skill_bounds(slot), x, screen_y):
                        battle.click_skill(slot)
                        return
            if battle.move_preview and cell is not None:
                battle.try_move(cell)
            return
        if controller.stage is Stage.SELECTION:
            if self.button_hit(self.menu_back_button, x, screen_y):
                controller.back_to_menu()
                return
            if self.button_hit(self.roster_confirm_button, x, screen_y):
                controller.confirm()
                return
            for index, character in enumerate(CHARACTERS):
                if self.button_hit(self.character_bounds(index), x, screen_y):
                    controller.select_character(character.identifier)
                    self._selection_started.pop(character.identifier, None)
                    break
            return
        if self.button_hit(self.deployment_confirm_button, x, screen_y):
            controller.confirm()
            return
        if self.button_hit(self.back_button, x, screen_y):
            controller.back_to_selection()
            return
        for index in range(4):
            if self.button_hit(self.deployment_slot_bounds(index), x, screen_y):
                controller.select_slot(index)
                return
        cell = self.cell_at_pixel(x, screen_y)
        occupant = controller.deployment.board.piece_at(cell) if cell is not None else None
        if occupant is not None and occupant.team is Team.BLUE:
            controller.select_slot(int(occupant.identifier[1:]) - 1)
            self.play_sound("ui_click")
        else:
            controller.place(cell)
            if not controller.failed:
                self.play_sound("move")
                if tutorial is not None and controller.deployment.ready:
                    controller.confirm()

    def draw(self) -> None:
        tutorial = self.controller.tutorial
        if tutorial is not None and tutorial.step == "ui" and tutorial.tour_index < 5:
            self.game = tutorial.preview
            super().draw()
        else:
            if self.controller.stage is not Stage.MOVEMENT:
                self.game = None
            self._draw_screen()
        if tutorial is not None and self.help_overlay is None:
            TutorialOverlay.draw(self, tutorial)
        if self.pause_menu.visible:
            self.pause_menu.draw(self)

    def _draw_screen(self) -> None:
        if self.controller.stage in (Stage.MENU, Stage.DIFFICULTY):
            self.draw_menu()
            return
        if self.controller.stage is Stage.GUIDE:
            self.guide.draw()
            return
        if self.controller.stage is Stage.MOVEMENT:
            self.game = self.controller.battle
            difficulty = self.controller.ai.policy.label if self.ai_turn else None
            super().draw(ai_difficulty=difficulty)
            if self.help_overlay is not None:
                self.help_overlay.draw(self)
            return
        self.draw_arena()
        if self.controller.stage is Stage.SELECTION:
            self.rectangle((0, 0, self.width - 1, self.height - 1), self.background, alpha=150)
        else:
            self.shade_arena_hud(929, 255)
        self.label(94, 1020, "전략 RPG 체스", 32)
        self.label(1360, 1020, "선택 → 배치 → 전투", 22, self.accent)
        if self.controller.stage is Stage.SELECTION:
            self.draw_selection()
            self.draw_action_button(self.menu_back_button, "메뉴로", self.muted, 20)
        else:
            self.draw_deployment()
        self.label(94, 134, self.controller.message, 20,
                   self.red if self.controller.failed else self.text)

    @property
    def guide(self) -> CharacterGuideView:
        if self.character_guide is None:
            self.character_guide = CharacterGuideView()
        return self.character_guide

    def draw_menu(self) -> None:
        self.draw_arena()
        self.rectangle((0, 0, self.width - 1, self.height - 1), self.background, alpha=180)
        self.centered_label(960, 885, "TBS CHESS", 46, self.accent)
        difficulty = self.controller.stage is Stage.DIFFICULTY
        self.centered_label(960, 810, "난이도 선택" if difficulty else "전략 RPG 체스", 32)
        if difficulty:
            entries = (("쉬움", "준비 중", False), ("보통", "노멀 AI와 대결합니다", True),
                       ("어려움", "준비 중", False))
        else:
            entries = (("난이도 선택", "난이도를 고르고 전투를 시작하세요", True),
                       ("기물 확인", "스킬과 영웅화를 직접 확인하세요", True),
                       ("튜토리얼", "기물 선택부터 승리까지 직접 배워보세요", True))
        for index, (title, description, enabled) in enumerate(entries):
            bounds = self.menu_button_bounds(index)
            left, bottom, right, top = bounds
            center = (left + right) // 2
            color = (self.accent if difficulty else self.blue) if enabled else self.muted
            self.rectangle(bounds, (28, 42, 56) if enabled else (27, 32, 40))
            self.rectangle(bounds, color if enabled else (65, 75, 88), False)
            self.centered_label(center, top - 57, f"0{index + 1}", 22, color)
            self.centered_label(center, bottom + 158, title, 32, self.text if enabled else self.muted)
            self.centered_label(center, bottom + 99, description, 18, self.muted)
            if enabled:
                self.centered_label(center, bottom + 44, "선택하기" if difficulty else "확인하기", 20, color)
        self.centered_label(960, 295, self.controller.message, 20, self.muted)
        if difficulty:
            self.draw_action_button(self.difficulty_back_button, "메뉴로 돌아가기", self.muted, 22)
        self.label(94, 52, "Esc  메뉴로 돌아가기" if difficulty else "Esc  종료", 16, self.muted)

    def button(self, bounds, title, enabled=True):
        self.rectangle(bounds, (46, 64, 77) if enabled else (31, 39, 49))
        self.rectangle(bounds, self.blue if enabled else (70, 82, 96), False)
        self.centered_label((bounds[0] + bounds[2]) // 2, (bounds[1] + bounds[3]) // 2, title, 20,
                            self.text if enabled else self.muted)

    def draw_selection(self):
        selected = self.controller.roster.selected
        now = monotonic()
        self.label(94, 962, "캐릭터 6종 중 4기 선택 · 선택 순서가 행동 순서가 됩니다", 20, self.muted)
        for index, character in enumerate(CHARACTERS):
            bounds = self.character_bounds(index)
            x, y = bounds[:2]
            chosen = character in selected
            self.rectangle(bounds, (31, 48, 59) if chosen else (27, 35, 46))
            self.rectangle(bounds, self.blue if chosen else (65, 79, 95), False)
            self.label(x + 22, y + 291, character.name, 26)
            self.label(x + 22, y + 252, f"{character.job.value}  /  {self.movement_labels[character.job]}", 18, self.muted)
            if chosen:
                started = self._selection_started.setdefault(character.identifier, now)
                self.character_animations.draw_idle(self._selection_pieces[index], x + 188, y + 55,
                                                    178, now - started)
            else:
                image = self.grayscale_image(character.image_name)
                layout = self.sprite_layouts[character.image_name]
                image.draw(*layout.placement(x + 188, y + 55, 178))
            self.label(x + 22, y + 31, "선택 해제" if chosen else "클릭하여 선택", 18,
                       self.blue if chosen else self.muted)
            self.label(x + 271, y + 31, f"체력 {character.max_hp}", 18, self.text)
            if chosen:
                self.label(x + 314, y + 291, f"{selected.index(character) + 1:02}", 26, self.accent)
        self.label(1360, 847, "선택한 순서", 22, self.muted)
        self.label(1603, 847, f"{len(selected)} / 4", 26, self.accent)
        for index in range(4):
            y = 756 - index * 96
            self.rectangle((1360, y - 36, 1684, y + 38), (27, 35, 46))
            character = selected[index] if index < len(selected) else None
            self.label(1380, y + 12, f"{index + 1:02}  {character.name if character else '선택 대기'}", 22,
                       self.text if character else self.muted)
            if character:
                self.label(1380, y - 16, character.job.value, 16, self.blue)
                self.portrait(character, 1640, y, 54, 54)
        self.button(self.roster_confirm_button, "배치하기  /  Enter", self.controller.roster.ready)
        self.label(1360, 299, "캐릭터 중복 선택 불가", 16, self.muted)
        self.label(1360, 268, "같은 직업의 다른 캐릭터 허용", 16, self.muted)
        self.label(94, 52, "클릭  선택·해제     Enter  배치 화면으로     Esc  메뉴로", 16, self.muted)

    def draw_deployment(self):
        deployment = self.controller.deployment
        self.label(94, 994, "왼쪽 진영에 4기 배치 · 상단 기물이나 배치된 기물을 눌러 위치 수정", 20, self.muted)
        for index, character in enumerate(deployment.selected):
            bounds = self.deployment_slot_bounds(index)
            x, bottom, _, top = bounds
            y = (bottom + top) // 2
            active = index == deployment.active_index
            self.rectangle(bounds, (36, 47, 60) if active else (26, 34, 45))
            self.rectangle(bounds, self.accent if active else (65, 79, 95), False)
            self.label(x + 18, y, f"청{index + 1} {character.name}", 22, self.blue)
            cell = deployment.positions[index]
            self.label(x + 285, y, Prototype.cell_name(cell) if cell is not None else "미배치", 18, self.muted)
        board = deployment.board
        current = next((p for p in board.pieces if p.identifier == f"청{deployment.active_index + 1}"), None)
        self.draw_board(board=board, current=current, area_action="배치")
        character = deployment.selected[deployment.active_index]
        self.portrait(character, 169, 203, 136, 126)
        self.label(258, 241, f"청{deployment.active_index + 1} {character.name}", 22, self.blue)
        self.label(258, 204, f"{character.job.value}  /  {self.movement_labels[character.job]}", 18)
        self.label(258, 170, f"배치 완료  {len(deployment.players)} / 4", 18, self.accent)
        self.draw_action_button(self.deployment_confirm_button, "전투 시작  /  Enter", self.blue, 22, deployment.ready)
        self.draw_action_button(self.back_button, "캐릭터 선택으로", self.muted, 20)
        self.label(896, 225, "상대 고정 편성", 18, self.red)
        self.label(896, 187, "슬레이어 · 워리어 · 아처 · 암살자", 18, self.muted)
        self.label(94, 52, "클릭  기물 선택·배치     Enter  4기 배치 후 전투 시작     Esc  캐릭터 선택으로", 16, self.muted)
