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
from ui_theme import ArenaTheme


class GameView(BattleView):
    roster_confirm_button = (1360, 338, 1684, 399)
    deployment_confirm_button = (1360, 187, 1726, 249)
    back_button = (1360, 110, 1726, 172)
    menu_back_button = (1690, 993, 1836, 1050)
    difficulty_back_button = (1110, 208, 1780, 268)

    def __init__(self, controller: GameController, *, music=None):
        super().__init__()
        self.controller = controller
        self.pause_menu = PauseMenu(music)
        self.help_overlay: BattleHelp | None = None
        self.character_guide: CharacterGuideView | None = None
        self._selection_pieces = tuple(character.create_piece(Team.BLUE, i, (0, 0))
                                       for i, character in enumerate(CHARACTERS, 1))
        self._selection_started: dict[str, float] = {}
        self._deployment_wait = None

    @staticmethod
    def menu_button_bounds(index):
        bottom = 656 - index * 178
        return 1110, bottom, 1780, bottom + 150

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
        if self.controller.stage is Stage.DEPLOYMENT:
            deployment = self.controller.deployment
            if deployment.roll_pending:
                if self.dice_view.showing(deployment.initiative):
                    return
                self.controller.complete_deployment_roll()
            if deployment.current_team is Team.RED:
                key = deployment, deployment.count
                wait = getattr(self, "_deployment_wait", None)
                if wait is None or wait[0] != key:
                    self._deployment_wait = key, monotonic() + .55
                elif monotonic() >= wait[1]:
                    self.controller.place_enemy()
                    self.play_sound("move")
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
        if controller.deployment.roll_pending:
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
        if (self.controller.stage is Stage.DEPLOYMENT
                and self.controller.deployment.roll_pending
                and not (tutorial and tutorial.modal)):
            self.dice_view.showing(self.controller.deployment.initiative)
            self.dice_view.draw_announcement(self, title="배치 순서 결정", first_label="선배치 · 첫 라운드 선공")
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
            self.rectangle((0, 0, self.width - 1, self.height - 1), self.background, alpha=105)
        else:
            self.shade_arena_hud(929, 255)
        self.panel((78, 930 if self.controller.stage is Stage.SELECTION else 985, 1842, 1068))
        self.label(104, 1030, "전략 RPG 체스", 32)
        self.label(1312, 1030, "01 편성   /   02 배치   /   03 전투", 18, self.accent)
        self.panel((78, 24, 1308, 78))
        if self.controller.stage is Stage.SELECTION:
            self.panel((78, 105, 1308, 163))
            self.draw_selection()
            self.draw_action_button(self.menu_back_button, "타이틀로", self.muted, 20)
        else:
            self.draw_deployment()
            self.panel((78, 91, 1308, 142))
        self.label(94, 134 if self.controller.stage is Stage.SELECTION else 116, self.controller.message, 20,
                   self.red if self.controller.failed else self.text)

    @property
    def guide(self) -> CharacterGuideView:
        if self.character_guide is None:
            self.character_guide = CharacterGuideView()
        return self.character_guide

    def draw_menu(self) -> None:
        self.draw_arena()
        self.rectangle((0, 0, self.width - 1, self.height - 1), self.background, alpha=75)
        for left in range(0, 1100, 44):
            alpha = round(145 * (1 - left / 1100) ** .65)
            self.rectangle((left, 0, left + 43, self.height - 1), self.background, alpha=alpha)
        difficulty = self.controller.stage is Stage.DIFFICULTY
        pico2d.draw_circle(540, 816, 67, *ArenaTheme.rim, filled=False)
        pico2d.draw_circle(540, 816, 60, *self.accent, filled=False)
        ArenaTheme.crystal(self, 540, 816, 45)
        self.centered_label(540, 701, "난이도 선택" if difficulty else "TBS CHESS", 64 if difficulty else 72, self.accent)
        self.centered_label(540, 634, "전투의 강도를 선택하세요" if difficulty else "전략 RPG 체스", 32)
        self.centered_label(540, 577, "한 수의 선택이, 전장의 운명을 바꾼다", 20, self.muted)
        ArenaTheme.rule(self, 182, 898, 525)
        for index, character_index in enumerate((1, 0, 3)):
            character = CHARACTERS[character_index]
            x = 326 + index * 214
            self.panel((x - 82, 251, x + 82, 286), self.accent)
            self.character_animations.draw_idle(self._selection_pieces[character_index], x, 284, 172, monotonic())
            self.centered_label(x, 268, character.name, 16, self.muted)
        self.label(1110, 887, "출전 준비" if difficulty else "여정을 시작하세요", 26, self.accent)
        if difficulty:
            entries = (("쉬움", "준비 중", False), ("보통", "노멀 AI와 전투합니다", True),
                       ("어려움", "준비 중", False))
        else:
            entries = (("전투 시작", "기물을 편성하고 전장에 배치합니다", True),
                       ("기물 도감", "각 기물의 능력과 움직임을 살펴봅니다", True),
                       ("튜토리얼", "기물 선택부터 첫 승리까지 배워봅니다", True))
        for index, (title, description, enabled) in enumerate(entries):
            bounds = self.menu_button_bounds(index)
            left, bottom, right, top = bounds
            pointer = getattr(self, "_pointer", None)
            hover = enabled and pointer is not None and left <= pointer[0] <= right and bottom <= pointer[1] <= top
            self.panel(bounds, self.blue if index != 2 else self.accent, selected=hover, enabled=enabled, button=True)
            self.label(left + 30, bottom + 79, f"0{index + 1}", 26, self.accent if enabled else self.muted)
            self.rectangle((left + 88, bottom + 28, left + 89, top - 28), ArenaTheme.rim)
            self.label(left + 118, bottom + 96, title, 32, self.text if enabled else self.muted)
            self.label(left + 118, bottom + 51, description, 18, self.muted)
            if enabled:
                self.label(right - 46, bottom + 79, ">", 26, self.accent)
        self.label(180, 178, self.controller.message, 18, self.muted)
        if difficulty:
            self.draw_action_button(self.difficulty_back_button, "타이틀로 돌아가기", self.muted, 22)
        self.label(94, 52, "Esc  타이틀로 돌아가기" if difficulty else "Esc  종료", 16, self.muted)

    def button(self, bounds, title, enabled=True):
        self.draw_action_button(bounds, title, self.blue, 20, enabled)

    def draw_selection(self):
        selected = self.controller.roster.selected
        now = monotonic()
        self.panel((1328, 240, 1730, 884), self.accent)
        self.label(104, 962, "함께할 4기를 선택하세요 · 선택 순서대로 행동합니다", 20, self.muted)
        for index, character in enumerate(CHARACTERS):
            bounds = self.character_bounds(index)
            x, y = bounds[:2]
            chosen = character in selected
            self.panel(bounds, self.blue if chosen else self.accent, selected=chosen)
            ArenaTheme.rule(self, x + 22, x + 354, y + 235)
            self.rectangle((x + 72, y + 57, x + 304, y + 67), self.blue if chosen else ArenaTheme.rim, alpha=75)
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
            self.panel((1360, y - 36, 1684, y + 38), self.blue if index < len(selected) else ArenaTheme.rim)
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
        self.label(104, 1000, "주사위 선배치 · 선택 순서대로 한 기씩 교대 배치 · 배치 후 위치 고정", 20, self.muted)
        for index, character in enumerate(deployment.selected):
            bounds = self.deployment_slot_bounds(index)
            x, bottom, _, top = bounds
            y = (bottom + top) // 2
            active = index == deployment.active_index and deployment.current_team is Team.BLUE
            self.panel(bounds, self.accent if active else self.blue, selected=active)
            self.label(x + 18, y, f"청{index + 1} {character.name}", 22, self.blue)
            cell = deployment.positions[index]
            self.label(x + 285, y, Prototype.cell_name(cell) if cell is not None else "대기", 18, self.muted)
        board = deployment.board
        legal = tuple((x, y) for x in range(4) for y in range(4) if board.piece_at((x, y)) is None
                      and deployment.current_team is Team.BLUE)
        self.draw_board(board=board, legal=legal, area_action="배치")
        character = deployment.selected[deployment.active_index]
        self.panel((78, 147, 820, 272), self.blue)
        self.panel((864, 150, 1320, 272), self.red)
        self.portrait(character, 169, 203, 118, 108)
        self.label(258, 241, f"청{deployment.active_index + 1} {character.name}", 22, self.blue)
        self.label(258, 204, f"{character.job.value}  /  {self.movement_labels[character.job]}", 18)
        self.label(258, 170, f"청팀 {len(deployment.players)} / 4     홍팀 {len(deployment.enemies)} / 4", 18, self.accent)
        self.draw_action_button(self.deployment_confirm_button, "전투 시작  /  Enter", self.blue, 22, deployment.ready)
        self.draw_action_button(self.back_button, "캐릭터 선택으로", self.muted, 20)
        turn = "배치 완료" if deployment.ready else (f"{deployment.current_team.value} 배치 차례" if deployment.current_team else "주사위 공개 중")
        self.label(896, 225, turn, 22, self.accent)
        self.label(896, 187, "근거리 2 · 원거리 1 · 조커 1", 18, self.muted)
        self.panel((1746, 286, 1906, 902))
        self.centered_label(1826, 877, "배치 순서", 18, self.accent)
        for order, (team, index, character) in enumerate(deployment.order):
            y = 824 - order * 69
            done = order < deployment.count
            active = order == deployment.count and deployment.current_team is not None
            color = self.team_color(team)
            self.panel((1758, y - 28, 1894, y + 29), self.accent if active else color, selected=active)
            self.portrait(character, 1785, y, 46, 50, grayscale=done)
            self.label(1813, y + 10, f"{'청' if team is Team.BLUE else '홍'}{index + 1}", 16, color)
            self.label(1813, y - 12, "완료" if done else character.name, 14, self.muted)
        self.label(94, 52, "청팀 차례  빈 칸 클릭     Enter  양측 배치 후 전투 시작     Esc  캐릭터 선택으로", 16, self.muted)
