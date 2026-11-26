"""기존 애니메이션 테스트를 재사용하는 플레이 전 기물 능력 안내."""

from textwrap import wrap

from animation_test import AnimationTestView
from cards import CARD_SKILLS, MAGIC_BOX, REDRAW, CardDraw, Suit
from character_data import CHARACTERS
from passives import DESCRIPTIONS
from skills import SKILLS
from turn_manager import TurnManager


class CharacterGuideView(AnimationTestView):
    back_button = (1580, 1025, 1832, 1067)
    normal_button = (96, 850, 284, 902)
    hero_button = (300, 850, 488, 902)

    def __init__(self):
        self.preview_hero = False
        super().__init__()

    @staticmethod
    def ability_bounds(slot):
        top = 818 - slot * 176
        return 1600, top - 162, 1880, top

    def reset(self, *, hero=None, empowered=False) -> None:
        if hero is not None:
            self.preview_hero = hero
        super().reset(hero=self.preview_hero, empowered=empowered)
        if self.preview_hero:
            self.subject.max_hp = self.selected.max_hp * 13 // 10
            self.subject.current_hp = self.subject.max_hp
        self.status = "버튼을 눌러 스킬과 상태 변화를 확인하세요."

    @property
    def preview_skills(self):
        if self.selected.identifier == "cardmaster":
            return CARD_SKILLS[self.test_suit][int(self.preview_hero)], REDRAW, MAGIC_BOX
        normal, hero, special = SKILLS[self.selected.identifier]
        return (*(hero if self.preview_hero else normal), special)

    def play_skill(self, slot: int) -> None:
        self.reset(hero=self.preview_hero or slot == 2, empowered=self.subject.empowered_mark)
        self.status = f"{self.preview_skills[slot].name} · {'영웅화' if self.preview_hero else '일반'}"
        self.game.open_attack()
        self.game.click_skill(slot)
        self.game.click_skill(slot)
        self.choose_card_target()

    def update(self) -> None:
        super().update()
        # 시연 후에도 선택한 기물의 능력을 표시한다. 실제 경기는 진행하지 않는다.
        if (self.game.pending_skill is None and self.game.pending_box_step is None and not self.game.redraw_pending
                and self.game.current is not self.subject):
            self.game.turns = TurnManager((self.subject, *(
                piece for piece in self.game.board.pieces if piece is not self.subject)))
            self.game.card_draw = (CardDraw(self.test_suit)
                                   if self.selected.identifier == "cardmaster" else None)

    def click(self, x, screen_y) -> None:
        for bounds, hero in ((self.normal_button, False), (self.hero_button, True)):
            left, bottom, right, top = bounds
            if left <= x <= right and bottom <= self.height - 1 - screen_y <= top:
                self.play_sound("ui_click")
                self.reset(hero=hero)
                return
        for slot in range(3):
            left, bottom, right, top = self.ability_bounds(slot)
            if left <= x <= right and bottom <= self.height - 1 - screen_y <= top:
                self.play_sound("ui_click")
                self.play_skill(slot)
                return
        super().click(x, screen_y)

    def draw(self) -> None:
        self.draw_scene(913, 244)
        self.label(96, 1048, "기물 확인", 32)
        self.draw_action_button(self.back_button, "메뉴로 돌아가기", self.muted, 20)
        for index, character in enumerate(CHARACTERS):
            left, bottom, right, top = bounds = self.button_bounds(index, 934, 1016)
            color = self.accent if character is self.selected else self.muted
            self.rectangle(bounds, (31, 43, 57))
            self.rectangle(bounds, color, False)
            self.portrait(character, left + 58, (bottom + top) // 2, 74, 76)
            self.label(left + 110, (bottom + top) // 2, character.name, 26, color)

        self.draw_action_button(self.normal_button, "일반", self.accent if not self.preview_hero else self.muted, 22)
        self.draw_action_button(self.hero_button, "영웅화", self.accent if self.preview_hero else self.muted, 22)
        if self.selected.identifier == "cardmaster":
            for index, suit in enumerate(Suit):
                self.draw_action_button(self.suit_bounds(index), suit.label,
                                        self.accent if suit is self.test_suit else self.muted, 22)

        self.draw_ability_details()
        self.label(96, 206, f"{self.selected.name} · {'영웅화' if self.preview_hero else '일반'}", 26, self.accent)
        self.label(490, 206, self.status, 20)
        controls = (*(skill.name for skill in self.preview_skills), "기절", "기절 해제", "사망", "초기화")
        for index, title in enumerate(controls):
            self.draw_action_button(self.button_bounds(index, 70, 153, len(controls)), title,
                                    self.accent if index == 2 else self.blue, 22,
                                    index != 4 or self.subject.stunned)
        self.label(96, 32, "영웅 스킬을 누르면 영웅화 상태로 전환됩니다.  /  Esc  메뉴로 돌아가기", 18, self.muted)
        if self.game.redraw_pending and self.card_revealing(self.game):
            self.draw_card_reveal()

    def draw_ability_details(self) -> None:
        self.rectangle((42, 290, 389, 828), (23, 31, 41), alpha=240)
        self.portrait(self.selected, 211, 733, 142, 142)
        self.centered_label(211, 634, self.selected.name, 26, self.accent)
        self.label(64, 592, f"{self.selected.job.value} · {self.movement_labels[self.selected.job]}", 18)
        self.label(64, 560, f"최대 체력  {self.subject.max_hp}", 20)
        self.label(64, 509, "패시브", 22, self.accent)
        for index, line in enumerate(DESCRIPTIONS[self.selected.identifier]):
            self.label(64, 475 - index * 26, line, 16)
        for index, line in enumerate(("마지막 생존 기물은 영웅화합니다.", "최대 체력 30% 증가 · 기물별 스킬 변화",
                                      "전용 영웅 스킬이 개방됩니다.", "영웅 스킬 사용 후 다음 라운드는 잠깁니다.")):
            self.label(64, 385 - index * 24, line, 14, self.muted)

        for slot, skill in enumerate(self.preview_skills):
            bounds = self.ability_bounds(slot)
            top = bounds[3]
            self.rectangle(bounds, (23, 31, 41), alpha=240)
            self.label(1616, top - 29, skill.name, 22, self.accent if slot == 2 else self.blue)
            self.label(1616, top - 62, "영웅 스킬" if slot == 2 else f"스킬 {slot + 1}", 16, self.muted)
            if skill.damage:
                self.label(1746, top - 62, f"기본 피해 {skill.damage}", 14)
            for index, line in enumerate(wrap(skill.effect.value, width=17)):
                self.label(1616, top - 92 - index * 24, line, 16)
            if slot == 2 and not self.preview_hero:
                self.label(1616, top - 141, "클릭하면 영웅화 후 시연", 16, self.muted)
            else:
                self.label(1616, top - 141, "클릭하여 시연", 16, self.muted)
