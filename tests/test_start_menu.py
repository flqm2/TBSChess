"""시작 화면의 진입 제한과 기물 시연이 실제 편성을 변경하지 않는지 검증한다."""

import sys
import unittest
from itertools import permutations
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Script"))

from battle_view import BattleView
from cards import Suit
from character_data import CHARACTERS
from character_guide import CharacterGuideView
from game_controller import GameController, Stage
from game_view import GameView
from main import handle_event
from initiative import InitiativeRoll
from piece import Team
from pico2d import pico2d
from tutorial_view import TutorialOverlay


def click_center(view, bounds):
    left, bottom, right, top = bounds
    view.click((left + right) // 2, view.height - 1 - (bottom + top) // 2)


class StartMenuTests(unittest.TestCase):
    def setUp(self):
        self.game = GameController()
        # 클릭과 화면 전환은 SDL 창이나 이미지 로딩 없이 검증한다.
        self.view = object.__new__(GameView)
        self.view.controller = self.game
        self.view.help_overlay = None
        self.view.character_guide = Mock()
        self.view._selection_started = {}

    def key(self, key):
        return handle_event(SimpleNamespace(type=pico2d.SDL_KEYDOWN, key=key), self.game, self.view)

    def test_only_normal_difficulty_starts_roster_selection(self):
        self.assertEqual(self.game.stage, Stage.MENU)
        click_center(self.view, self.view.menu_button_bounds(0))
        self.assertEqual(self.game.stage, Stage.DIFFICULTY)
        for index, difficulty in ((0, "easy"), (2, "hard")):
            click_center(self.view, self.view.menu_button_bounds(index))
            self.assertFalse(self.game.choose_difficulty(difficulty))
            self.key(pico2d.SDLK_RETURN)
            self.assertEqual(self.game.stage, Stage.DIFFICULTY)
        click_center(self.view, self.view.menu_button_bounds(1))
        self.assertEqual(self.game.stage, Stage.SELECTION)
        self.assertIsNone(self.game.battle)
        self.assertIsNotNone(self.game.ai)

    def test_tutorial_starts_selection_and_enter_requires_four_pieces(self):
        click_center(self.view, self.view.menu_button_bounds(2))
        self.key(pico2d.SDLK_RETURN)
        self.assertEqual(self.game.stage, Stage.SELECTION)
        self.assertEqual(self.game.tutorial.step, "selection")
        self.assertIsNone(self.game.deployment)
        self.assertFalse(self.game.choose_difficulty("normal"))

    def test_tutorial_ui_tour_blocks_deployment_and_keyboard_shortcuts(self):
        self.game.start_tutorial()
        for character in CHARACTERS[:4]:
            self.game.select_character(character.identifier)
        self.game.confirm()
        for index in range(6):
            self.assertEqual(self.game.tutorial.tour_index, index)
            self.key(pico2d.SDLK_RETURN)
            self.game.place((0, 0))
            self.assertEqual(self.game.stage, Stage.DEPLOYMENT)
            self.assertEqual(self.game.deployment.positions, [None] * 4)
            click_center(self.view, TutorialOverlay.next_button)
        self.assertEqual(self.game.tutorial.step, "deployment")
        self.assertIsNone(self.game.tutorial.preview)

    def test_tutorial_auto_starts_after_four_placements_and_limits_actions(self):
        self.game.start_tutorial()
        for character in CHARACTERS[:4]:
            self.game.select_character(character.identifier)
        self.game.confirm()
        for _ in range(6):
            click_center(self.view, TutorialOverlay.next_button)
        for cell in ((0, 0), (1, 1), (2, 2), (3, 3)):
            x, y = self.view.cell_center(cell)
            self.view.click(x, self.view.height - 1 - y)
        self.assertEqual(self.game.stage, Stage.MOVEMENT)
        self.assertEqual(self.game.tutorial.step, "move_intro")
        click_center(self.view, TutorialOverlay.next_button)
        self.view.combat_animating = Mock(return_value=False)
        self.view.initiative_revealing = Mock(return_value=False)
        self.view.card_revealing = Mock(return_value=False)
        self.view.action_panel_progress = Mock(return_value=1)
        self.view.update_combat = Mock()
        self.view.help_button = (1829, 22, 1891, 80)
        click_center(self.view, self.view.attack_button)
        self.assertIsNone(self.game.battle.action_mode)
        click_center(self.view, self.view.move_button)
        x, y = self.view.cell_center(self.game.battle.legal_moves[0])
        self.view.click(x, self.view.height - 1 - y)
        self.view.update()
        self.assertEqual(self.game.tutorial.step, "attack_intro")
        click_center(self.view, TutorialOverlay.next_button)
        click_center(self.view, self.view.attack_button)
        click_center(self.view, self.view.skill_bounds(1))
        self.assertIsNone(self.game.battle.selected_skill)
        self.assertFalse(self.view.ai_turn)
        self.assertTrue(self.key(pico2d.SDLK_ESCAPE))
        self.assertEqual(self.game.stage, Stage.MENU)
        self.assertIsNone(self.game.tutorial)

    def test_guide_and_difficulty_return_without_exiting(self):
        for index, stage in ((0, Stage.DIFFICULTY), (1, Stage.GUIDE)):
            click_center(self.view, self.view.menu_button_bounds(index))
            self.assertEqual(self.game.stage, stage)
            self.key(pico2d.SDLK_RETURN)
            self.assertEqual(self.game.stage, stage)
            self.assertTrue(self.key(pico2d.SDLK_ESCAPE))
            self.assertEqual(self.game.stage, Stage.MENU)
        self.assertFalse(self.key(pico2d.SDLK_ESCAPE))

    def test_guide_back_button_and_simulation_are_isolated(self):
        self.game.open_difficulty()
        self.game.choose_difficulty("normal")
        self.game.select_character("mage")
        self.game.back_to_menu()
        self.game.open_guide()
        self.view.update()
        self.view.character_guide.update.assert_called_once()
        click_center(self.view, CharacterGuideView.back_button)
        self.view.character_guide.click.assert_not_called()
        self.assertEqual(self.game.stage, Stage.MENU)
        self.assertEqual([c.identifier for c in self.game.roster.selected], ["mage"])
        self.assertIsNone(self.game.battle)

    def test_roster_deployment_battle_and_restart_still_connect(self):
        self.game.open_difficulty()
        self.game.choose_difficulty("normal")
        for character in CHARACTERS[:4]:
            self.game.select_character(character.identifier)
        self.game.confirm()
        self.assertEqual(self.game.stage, Stage.DEPLOYMENT)
        self.assertTrue(self.key(pico2d.SDLK_ESCAPE))
        self.assertEqual(self.game.stage, Stage.SELECTION)
        self.game.confirm()
        for cell in ((0, 0), (1, 0), (2, 0), (3, 0)):
            self.game.place(cell)
        self.game.confirm()
        self.assertEqual(self.game.stage, Stage.MOVEMENT)
        self.assertEqual(len(self.game.battle.board.pieces), 8)
        self.assertFalse(self.game.restart())
        self.game.battle.winner = self.game.battle.current.team
        self.assertTrue(self.game.restart())
        self.assertEqual(self.game.stage, Stage.SELECTION)
        self.assertEqual(self.game.roster.selected, ())


class TutorialFlowTests(unittest.TestCase):
    @staticmethod
    def cast(battle, slot):
        battle.open_attack()
        battle.click_skill(slot)
        battle.click_skill(slot)
        assert battle.pending_skill is not None
        battle.apply_pending_impact()
        battle.resolve_pending_skill()

    def test_every_ordered_roster_wins_with_either_final_initiative(self):
        for first in Team:
            roll = InitiativeRoll(((6, 1) if first is Team.BLUE else (1, 6),))
            with patch("final_battle.roll_initiative", return_value=roll):
                for roster in permutations(CHARACTERS, 4):
                    with self.subTest(first=first, roster=tuple(c.identifier for c in roster)):
                        game = GameController()
                        game.start_tutorial()
                        tutorial = game.tutorial
                        for character in roster:
                            game.select_character(character.identifier)
                        game.confirm()
                        for _ in range(6):
                            tutorial.advance()
                        for cell in ((0, 0), (1, 1), (2, 2), (3, 3)):
                            game.place(cell)
                        game.confirm()
                        battle = game.battle
                        tutorial.advance()
                        self.assertTrue(battle.try_move(battle.legal_moves[0]))
                        tutorial.observe(busy=False)
                        self.assertEqual(tutorial.step, "attack_intro")
                        tutorial.advance()
                        self.cast(battle, 0)
                        tutorial.observe(busy=False)
                        self.assertEqual(tutorial.step, "kill_intro")
                        tutorial.advance()
                        tutorial.observe(busy=True)
                        self.assertEqual(tutorial.step, "hero_wait")
                        tutorial.observe(busy=False)
                        self.assertTrue(tutorial.actor.hero)
                        self.assertEqual(len([p for p in battle.board.living_pieces if p.team is Team.BLUE]), 1)
                        tutorial.advance()
                        self.cast(battle, 2)
                        self.assertTrue(battle.final_opening_pending)
                        self.assertEqual(len(battle.board.living_pieces), 2)
                        tutorial.observe(busy=True)
                        self.assertEqual(tutorial.step, "hero")
                        battle.complete_final_opening()
                        self.assertIs(battle.current.team, first)
                        tutorial.observe(busy=False)
                        self.assertEqual(tutorial.step, "final_intro")
                        tutorial.advance()
                        if first is Team.RED:
                            self.assertEqual(tutorial.step, "final_reply")
                            battle.resolve_pending_skill()
                            tutorial.observe(busy=False)
                        self.assertEqual(tutorial.step, "final")
                        self.assertIs(battle.current, tutorial.actor)
                        self.cast(battle, 0)
                        tutorial.observe(busy=False)
                        self.assertIs(battle.winner, Team.BLUE)
                        self.assertEqual(tutorial.step, "complete")
                        game.finish_tutorial()
                        self.assertEqual(game.stage, Stage.MENU)
                        self.assertIsNone(game.tutorial)


class CharacterGuideTests(unittest.TestCase):
    def setUp(self):
        with patch.object(BattleView, "__init__", return_value=None):
            self.view = CharacterGuideView()
        self.view.update_combat = Mock()
        self.view.card_revealing = Mock(return_value=False)
        self.view._sync_combat = Mock()

    def settle_skill(self):
        for _ in range(8):
            if self.view.game.pending_skill is not None:
                self.view.game.resolve_pending_skill()
            while self.view.game.pending_box_step is not None:
                self.view.game.complete_box_step()
            self.view.update()
            if self.view.game.pending_skill is None and not self.view.game.redraw_pending:
                break
        self.assertIsNone(self.view.game.pending_skill)
        self.assertFalse(self.view.game.redraw_pending)
        self.assertIs(self.view.game.current, self.view.subject)

    def test_all_characters_preview_normal_and_hero_skills(self):
        for character in CHARACTERS:
            for hero in (False, True):
                for slot in range(3):
                    with self.subTest(character=character.identifier, hero=hero, slot=slot):
                        self.view.selected = character
                        self.view.reset(hero=hero)
                        expected = self.view.preview_skills[slot].name
                        self.view.play_skill(slot)
                        self.assertIsNotNone(self.view.game.pending_skill)
                        self.assertEqual(self.view.game.pending_skill.skill.name, expected)
                        self.settle_skill()
                        self.assertEqual(self.view.subject.hero, hero or slot == 2)

    def test_all_card_suits_and_redraw_can_finish(self):
        self.view.selected = CHARACTERS[-1]
        for hero in (False, True):
            for suit in Suit:
                for slot in (0, 1):
                    with self.subTest(hero=hero, suit=suit, slot=slot), patch("prototype.choice", return_value=suit):
                        self.view.test_suit = suit
                        self.view.reset(hero=hero)
                        self.view.play_skill(slot)
                        self.settle_skill()

    def test_hero_mode_survives_status_and_reset_buttons(self):
        self.view.reset(hero=True)
        self.view.apply_stun()
        self.assertTrue(self.view.subject.stunned)
        self.assertTrue(self.view.subject.hero)
        self.view.release_stun()
        self.assertFalse(self.view.subject.stunned)
        self.view.apply_death()
        self.assertEqual(self.view.subject.current_hp, 0)
        self.view.reset()
        self.assertTrue(self.view.subject.hero)
        self.assertEqual(self.view.subject.current_hp, self.view.selected.max_hp * 13 // 10)
        click_center(self.view, self.view.normal_button)
        self.assertFalse(self.view.subject.hero)
        self.assertEqual(self.view.subject.max_hp, self.view.selected.max_hp)

    def test_ability_card_plays_hero_skill_directly(self):
        click_center(self.view, self.view.ability_bounds(2))
        self.assertTrue(self.view.subject.hero)
        self.assertEqual(self.view.game.pending_skill.slot, 2)
        self.settle_skill()


if __name__ == "__main__":
    unittest.main()
