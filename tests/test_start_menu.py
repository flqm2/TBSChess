"""시작 화면의 진입 제한과 기물 시연이 실제 편성을 변경하지 않는지 검증한다."""

import sys
import unittest
import random
from itertools import permutations
from pathlib import Path
from collections import Counter
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Script"))

from battle_view import BattleView
from cards import BoxStep, CardDraw, Suit
from character_data import CHARACTERS, CHARACTER_BY_ID
from character_guide import CharacterGuideView
from game_controller import GameController, Stage
from game_view import GameView
from main import handle_event, music_scene
from initiative import InitiativeRoll
from piece import Job, Team
from pico2d import pico2d
from tutorial_view import TutorialOverlay
from sound_effects import SoundEffects
from background_music import BackgroundMusic
from dice_view import DiceView
from prototype import Hit, SkillCast, Prototype
from pause_menu import PauseMenu
from game_clock import GameClock
from deployment import Deployment
from ai_controller import AIAction, AIController, NormalPolicy
from turn_manager import TurnManager


def click_center(view, bounds):
    left, bottom, right, top = bounds
    view.click((left + right) // 2, view.height - 1 - (bottom + top) // 2)


def finish_deployment(game, view=None):
    game.complete_deployment_roll()
    cells = iter(((0, 0), (1, 1), (2, 2), (3, 3)))
    while game.stage is Stage.DEPLOYMENT and not game.deployment.ready:
        if game.deployment.current_team is Team.RED:
            game.place_enemy()
        elif view is None:
            game.place(next(cells))
        else:
            x, y = view.cell_center(next(cells))
            view.click(x, view.height - 1 - y)


class StartMenuTests(unittest.TestCase):
    def setUp(self):
        self.game = GameController()
        # 클릭과 화면 전환은 SDL 창이나 이미지 로딩 없이 검증한다.
        self.view = object.__new__(GameView)
        self.view.controller = self.game
        self.view.help_overlay = None
        self.view.character_guide = Mock()
        self.view._selection_started = {}
        self.view.pause_menu = PauseMenu(clock=GameClock())

    def tearDown(self):
        self.view.pause_menu.close()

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
        finish_deployment(self.game, self.view)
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
        self.assertTrue(self.view.pause_menu.visible)
        self.assertEqual(self.game.stage, Stage.MOVEMENT)
        self.assertTrue(self.key(pico2d.SDLK_ESCAPE))
        click_center(self.view, TutorialOverlay.exit_button)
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
        finish_deployment(self.game)
        self.game.confirm()
        self.assertEqual(self.game.stage, Stage.MOVEMENT)
        self.assertEqual(len(self.game.battle.board.pieces), 8)
        self.assertFalse(self.game.restart())
        self.game.battle.winner = self.game.battle.current.team
        self.assertTrue(self.game.restart())
        self.assertEqual(self.game.stage, Stage.SELECTION)
        self.assertEqual(self.game.roster.selected, ())


class DeploymentTests(unittest.TestCase):
    def test_dice_gate_alternation_order_and_initial_initiative(self):
        for first in Team:
            roll = InitiativeRoll(((3, 3), (6, 1) if first is Team.BLUE else (1, 6)))
            d = Deployment(CHARACTERS[:4], initiative=roll, rng=random.Random(12))
            self.assertEqual(d.board.pieces, ())
            with self.assertRaises(ValueError):
                d.place((0, 0))
            with self.assertRaises(ValueError):
                d.place_enemy()
            d.complete_roll()
            for count, (team, index, character) in enumerate(d.order):
                self.assertIs(d.current_team, team)
                self.assertEqual(d.count, count)
                if team is Team.BLUE:
                    d.place((index, index))
                    self.assertEqual(d.players[-1].character_id, character.identifier)
                else:
                    d.place_enemy()
                    self.assertEqual(d.enemies[-1].character_id, character.identifier)
            self.assertTrue(d.ready)
            self.assertIsNone(d.current_team)
            game = GameController()
            game.deployment = d
            game.stage = Stage.DEPLOYMENT
            with patch("prototype.roll_initiative", side_effect=AssertionError("중복 추첨")):
                game.confirm()
            self.assertIs(game.battle.initiative, roll)
            self.assertEqual(tuple((p.team, int(p.identifier[1:]) - 1) for p in game.battle.turns.order),
                             tuple((team, index) for team, index, _ in d.order))

    def test_blue_placement_bounds_occupancy_and_committed_order(self):
        d = Deployment(CHARACTERS[:4], initiative=InitiativeRoll(((6, 1),)))
        d.complete_roll()
        for invalid in (None, (-1, 0), (4, 0), (0, 4)):
            with self.assertRaises(ValueError):
                d.place(invalid)
        with self.assertRaises(ValueError):
            d.select_slot(2)
        d.place((0, 0))
        with self.assertRaises(ValueError):
            d.place((1, 1))
        with self.assertRaises(ValueError):
            d.select_slot(0)
        d.place_enemy()
        with self.assertRaises(ValueError):
            d.place((0, 0))
        self.assertEqual(d.positions, [(0, 0), None, None, None])

    def test_random_rosters_positions_and_job_composition(self):
        layouts, rosters = set(), set()
        for seed in range(40):
            d = Deployment(CHARACTERS[:4], initiative=InitiativeRoll(((6, 1),)), rng=random.Random(seed))
            d.complete_roll()
            for index in range(4):
                d.place((index, index))
                d.place_enemy()
            self.assertEqual(Counter(p.job for p in d.enemies), {Job.MELEE: 2, Job.RANGED: 1, Job.JOKER: 1})
            self.assertEqual(len({p.position for p in d.board.pieces}), 8)
            self.assertTrue(all(d.board.in_territory(p.team, p.position) for p in d.board.pieces))
            layouts.add(tuple(p.position for p in d.enemies))
            rosters.add(tuple(p.character_id for p in d.enemies))
        self.assertGreater(len(layouts), 30)
        self.assertGreater(len(rosters), 10)

    def test_view_waits_for_dice_and_places_only_one_enemy_per_turn(self):
        game = GameController()
        game.stage = Stage.DEPLOYMENT
        d = game.deployment = Deployment(CHARACTERS[:4], initiative=InitiativeRoll(((1, 6),)))
        view = object.__new__(GameView)
        view.controller = game
        view.pause_menu = SimpleNamespace(visible=False)
        view.help_overlay = None
        view.dice_view = Mock()
        view.dice_view.showing.return_value = True
        view.play_sound = Mock()
        with patch("game_view.monotonic", return_value=10):
            view.update()
            self.assertEqual(d.count, 0)
            self.assertTrue(d.roll_pending)
            view.dice_view.showing.return_value = False
            view.update()
            self.assertFalse(d.roll_pending)
            self.assertEqual(d.count, 0)
        with patch("game_view.monotonic", return_value=11):
            view.update()
            view.update()
        self.assertEqual(d.count, 1)
        self.assertIs(d.current_team, Team.BLUE)
        self.assertEqual(len(d.enemies), 1)


class NormalAITests(unittest.TestCase):
    def battle(self, character, cell, *, blues=(("slayer", (0, 1)), ("warrior", (0, 3))), ally=(7, 3)):
        red = CHARACTER_BY_ID[character].create_piece(Team.RED, 1, cell)
        friend = CHARACTER_BY_ID["warrior"].create_piece(Team.RED, 2, ally)
        enemies = tuple(CHARACTER_BY_ID[key].create_piece(Team.BLUE, i, pos)
                        for i, (key, pos) in enumerate(blues, 1))
        battle = Prototype((red, friend, *enemies))
        battle.turns = TurnManager((red, *enemies, friend))
        battle._draw_turn_card()
        return battle

    def test_archer_moves_into_real_range_instead_of_toward_enemy_body(self):
        battle = self.battle("archer", (4, 1))
        policy = NormalPolicy()
        action = policy.choose(battle)
        self.assertIn(action.destination, ((5, 0), (5, 2)))
        board, mover = policy.project(battle.board, battle.current, action.destination)
        self.assertGreater(max(policy.attack_score(battle, board, mover, s) or 0
                               for s in battle.skills[:2]), 0)

    def test_safe_frontline_holds_and_ai_wait_completes_turn(self):
        battle = self.battle("slayer", (4, 1))
        policy = NormalPolicy()
        self.assertEqual(policy.choose(battle), AIAction())
        controller = AIController(policy)
        current = battle.current
        controller.update(battle, 0)
        self.assertIs(battle.current, current)
        controller.update(battle, 1)
        self.assertIsNot(battle.current, current)
        self.assertEqual(current.position, (4, 1))
        self.assertIn("대기", battle.history[0])

    def test_dangerous_square_is_abandoned_for_safe_square(self):
        battle = self.battle("warrior", (6, 1), blues=(("archer", (1, 1)), ("slayer", (0, 3))))
        battle.current.current_hp = 20
        policy = NormalPolicy()
        self.assertGreater(policy.risk(battle, battle.board, battle.current), 0)
        action = policy.choose(battle)
        self.assertIn(action.destination, battle.legal_moves)
        board, mover = policy.project(battle.board, battle.current, action.destination)
        self.assertEqual(policy.risk(battle, board, mover), 0)

    def test_path_goes_around_ally_and_does_not_move_back(self):
        battle = self.battle("slayer", (6, 1), blues=(("slayer", (3, 1)), ("warrior", (0, 3))), ally=(5, 1))
        policy = NormalPolicy()
        visited = [battle.current.position]
        for _ in range(4):
            action = policy.choose(battle)
            if action.skill_slot is not None:
                break
            self.assertIsNotNone(action.destination)
            self.assertIn(action.destination, battle.legal_moves)
            self.assertNotIn(action.destination, visited)
            battle.current.position = action.destination
            visited.append(action.destination)
        self.assertGreater(len(visited), 2)
        self.assertIsNotNone(policy.choose(battle).skill_slot)

    def test_attack_priority_and_friendly_fire_are_scored(self):
        battle = self.battle("slayer", (4, 1), blues=(("slayer", (3, 1)), ("warrior", (0, 3))))
        self.assertIsNotNone(NormalPolicy().choose(battle).skill_slot)
        battle = self.battle("assassin", (6, 1), ally=(5, 1))
        battle.board.pieces[1].current_hp = 1
        policy = NormalPolicy()
        self.assertLess(policy.attack_score(battle, battle.board, battle.current, battle.skills[1]), 0)
        self.assertNotEqual(policy.choose(battle).skill_slot, 1)

    def test_gambler_heals_and_redraws_unhelpful_cards(self):
        battle = self.battle("cardmaster", (6, 1), ally=(5, 1))
        battle.card_draw = CardDraw(Suit.HEART)
        battle.board.pieces[1].current_hp -= 50
        self.assertEqual(NormalPolicy().choose(battle).skill_slot, 0)
        battle.board.pieces[1].current_hp = battle.board.pieces[1].max_hp
        self.assertEqual(NormalPolicy().choose(battle).skill_slot, 1)

    def test_club_improves_both_pieces_and_chooses_target(self):
        battle = self.battle("cardmaster", (4, 1), blues=(("slayer", (3, 1)), ("warrior", (2, 3))), ally=(7, 1))
        battle.card_draw = CardDraw(Suit.CLUB)
        controller = AIController(NormalPolicy())
        self.assertEqual(controller.policy.choose(battle), AIAction(skill_slot=0, target_cell=(7, 1)))
        caster = battle.current
        controller.update(battle, 0)
        controller.update(battle, 1)
        self.assertTrue(battle.card_target_pending)
        controller.update(battle, 2)
        self.assertEqual(caster.position, (7, 1))
        self.assertEqual(battle.board.pieces[1].position, (4, 1))
        self.assertIsNot(battle.current, caster)

    def test_choose_does_not_change_live_board_or_piece_state(self):
        battle = self.battle("archer", (4, 1))
        before = [(p.position, p.current_hp, p.facing, dict(p.marks), p.shield) for p in battle.board.pieces]
        NormalPolicy().choose(battle)
        self.assertEqual(before, [(p.position, p.current_hp, p.facing, dict(p.marks), p.shield)
                                  for p in battle.board.pieces])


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
                        finish_deployment(game)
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


class SoundEffectsTests(unittest.TestCase):
    def bank(self, battle):
        bank = SoundEffects(Path(__file__).resolve().parents[1] / "Resource" / "Sounds")
        bank.play = Mock()
        bank.sync(battle)
        return bank

    def sample(self, character, slot=0):
        with patch.object(BattleView, "__init__", return_value=None):
            view = CharacterGuideView()
        view.selected = next(c for c in CHARACTERS if c.identifier == character)
        view.reset(hero=slot == 2)
        return view, view.game

    def test_all_30_cues_are_mapped_to_existing_assets(self):
        bank = SoundEffects(Path(__file__).resolve().parents[1] / "Resource" / "Sounds")
        expected = set(bank.common_cues)
        expected.update(cue for cues in bank.skill_sounds.values() for cue in cues)
        expected.update(f"cardmaster/{name}" for name in bank.card_sounds.values())
        actual = {p.relative_to(bank.directory).with_suffix("").as_posix() for p in bank.directory.rglob("*.wav")}
        self.assertEqual(expected, actual)
        self.assertEqual(len(actual), 30)

    def test_every_character_and_skill_uses_its_own_sound_once(self):
        for character in CHARACTERS:
            for slot in range(3):
                with self.subTest(character=character.identifier, slot=slot):
                    view, battle = self.sample(character.identifier, slot)
                    bank = self.bank(battle)
                    battle.open_attack()
                    battle.click_skill(slot)
                    battle.click_skill(slot)
                    bank.sync(battle)
                    for _ in range(3):
                        bank.update_attack(battle, 5, 1, 2)
                    cue = bank.skill_sounds[character.identifier][slot]
                    calls = [c.args[0] for c in bank.play.call_args_list]
                    self.assertEqual(calls.count(cue), 0 if character.identifier == "cardmaster" and slot == 2 else 1)

    def test_sword_sound_leads_impact_and_multiple_hits_do_not_restart_it(self):
        _, battle = self.sample("slayer", 2)
        bank = self.bank(battle)
        battle.open_attack()
        battle.click_skill(2)
        battle.click_skill(2)
        bank.sync(battle)
        bank.update_attack(battle, .49, .75, 1.5)
        bank.play.assert_not_called()
        bank.update_attack(battle, .50, .75, 1.5)
        for cell in battle.pending_skill.cells:
            battle.apply_pending_impact((cell,))
            bank.sync(battle)
        calls = [c.args[0] for c in bank.play.call_args_list]
        self.assertEqual(calls.count("slayer/hero_greatsword"), 1)

    def test_card_suit_survives_turn_change_after_skill_resolution(self):
        for suit in Suit:
            with self.subTest(suit=suit):
                _, battle = self.sample("cardmaster")
                battle.card_draw = CardDraw(suit)
                bank = self.bank(battle)
                battle.open_attack()
                battle.click_skill(0)
                battle.click_skill(0)
                if battle.card_target_pending:
                    battle.choose_card_target(battle.skill_preview[0])
                bank.sync(battle)
                battle.resolve_pending_skill()
                self.assertIsNone(battle.card_draw)
                bank.sync(battle)
                bank.sync(battle)
                calls = [c.args[0] for c in bank.play.call_args_list]
                self.assertEqual(calls.count("cardmaster/skill1_card_throw"), 1)
                self.assertEqual(calls.count(f"cardmaster/{bank.card_sounds[suit.slug]}"), 1)
                if suit is Suit.HEART:
                    self.assertNotIn("heal", calls)

    def test_box_phases_repeat_per_step_and_omit_blink_at_last_cell(self):
        _, battle = self.sample("cardmaster", 2)
        bank = self.bank(battle)
        battle.open_attack()
        battle.click_skill(2)
        battle.click_skill(2)
        bank.sync(battle)
        battle.resolve_pending_skill()
        for elapsed in (0, .1, .3, .4, .6, .7):
            bank.update_box(battle, elapsed)
        portions = [(c.kwargs.get("start"), c.kwargs.get("end")) for c in bank.play.call_args_list]
        self.assertEqual(portions, [(0, .28), (.28, .78), (.83, 1.42)])
        bank.play.reset_mock()
        battle.pending_box_step.destination = None
        # 새 객체는 다음 적 차례의 마지막 상자 칸을 뜻한다.
        step = battle.pending_box_steps.popleft()
        battle.pending_box_steps.append(BoxStep(step.box, None))
        for elapsed in (0, .1, .3, .6):
            bank.update_box(battle, elapsed)
        self.assertEqual(len(bank.play.call_args_list), 1)
        self.assertEqual(bank.play.call_args.kwargs, {"start": .28, "end": .78})

    def test_awaken_stun_death_and_heal_are_not_repeated(self):
        view, battle = self.sample("warrior")
        bank = self.bank(battle)
        subject = view.subject
        subject.hero = True
        subject.current_hp += 30
        bank.sync(battle)
        self.assertEqual([c.args[0] for c in bank.play.call_args_list], ["hero_awaken"])
        subject.stunned = True
        bank.sync(battle)
        subject.current_hp = 0
        battle.last_cast = SkillCast((), (Hit(subject.identifier, subject.position, 20, stun_applied=True),))
        bank.sync(battle)
        bank.sync(battle)
        counts = Counter(c.args[0] for c in bank.play.call_args_list)
        self.assertEqual(counts["death"], 1)
        self.assertEqual(counts["hit"], 1)
        ally = next(p for p in battle.board.pieces if p.identifier == "청2")
        ally.current_hp += 10
        bank.sync(battle)
        bank.sync(battle)
        self.assertEqual([c.args[0] for c in bank.play.call_args_list].count("heal"), 1)

    def test_dice_audio_waits_for_opening_delay_and_replays_only_for_ties(self):
        with patch("dice_view.pico2d.load_image", return_value=SimpleNamespace(w=300, h=300)):
            sounds = Mock()
            dice = DiceView(Path("die_face.png"), sounds=sounds)
        clock = [100.0]
        roll = InitiativeRoll(((3, 3), (6, 2)))
        with patch("dice_view.monotonic", side_effect=lambda: clock[0]):
            dice.showing(roll, delay=1)
            sounds.play.assert_not_called()
            clock[0] = 101.0
            dice.showing(roll)
            dice.showing(roll)
            self.assertEqual(sounds.play.call_count, 1)
            clock[0] += dice.roll_seconds + dice.tie_seconds
            dice.showing(roll)
            self.assertEqual(sounds.play.call_count, 2)
            clock[0] += 5
            dice.showing(roll)
            self.assertEqual(sounds.play.call_count, 2)

    def test_gambler_revival_plays_heal_and_real_death_plays_death(self):
        view, battle = self.sample("cardmaster")
        bank = self.bank(battle)
        target = view.subject
        caster = next(p for p in battle.board.pieces if p.team is Team.RED)
        for revived in (True, False):
            result = battle._hit(caster, target, 10000, set())
            self.assertEqual(result.revived, revived)
            battle.last_cast = SkillCast((target.position,), (
                Hit(target.identifier, target.position, result.damage, passive_triggered=result.passive_triggered),
            ), caster.identifier)
            bank.play.reset_mock()
            bank.sync(battle)
            calls = [c.args[0] for c in bank.play.call_args_list]
            self.assertIn("heal" if revived else "death", calls)
            self.assertNotIn("death" if revived else "heal", calls)


class PauseMenuTests(unittest.TestCase):
    def setUp(self):
        self.time = [100.0]
        self.clock = GameClock(lambda: self.time[0])
        self.game = GameController()
        deployment = Deployment(CHARACTERS[:4])
        deployment.positions[:] = [(0, 0), (1, 1), (2, 2), (3, 3)]
        deployment.enemy_positions[:] = [(5, 0), (5, 2), (7, 1), (6, 3)]
        self.game.start_battle((*deployment.players, *deployment.enemies))
        self.view = object.__new__(GameView)
        self.view.controller = self.game
        self.view.help_overlay = None
        self.view.pause_menu = PauseMenu(clock=self.clock)
        self.view.update_combat = Mock()
        self.view.play_sound = Mock()
        self.view._selection_started = {}
        self.view._stun_visible_until = {}
        self.view.hero_effects = Mock()
        self.view.attack_effects = Mock()
        self.view.box_effects = Mock()

    def tearDown(self):
        self.view.pause_menu.close()

    def key(self):
        return handle_event(SimpleNamespace(type=pico2d.SDL_KEYDOWN, key=pico2d.SDLK_ESCAPE), self.game, self.view)

    def test_escape_blocks_battle_inputs_and_preserves_time_on_resume(self):
        self.assertTrue(self.key())
        self.assertTrue(self.view.pause_menu.visible)
        self.time[0] += 30
        self.assertEqual(self.clock.now(), 100)
        self.view.update()
        self.view.update_combat.assert_not_called()
        click_center(self.view, self.view.attack_button)
        self.assertIsNone(self.game.battle.action_mode)
        self.assertTrue(self.key())
        self.assertFalse(self.view.pause_menu.visible)
        self.time[0] += .2
        self.assertAlmostEqual(self.clock.now(), 100.2)
        self.assertEqual(self.game.stage, Stage.MOVEMENT)

    def test_volume_slider_mute_and_resume_button(self):
        self.key()
        menu = self.view.pause_menu
        click_center(self.view, menu.slider)
        self.assertEqual(menu.music.volume_percent, 50)
        motion = SimpleNamespace(type=pico2d.SDL_MOUSEMOTION, x=1400, y=0)
        handle_event(motion, self.game, self.view)
        self.assertEqual(menu.music.volume_percent, 100)
        release = SimpleNamespace(type=pico2d.SDL_MOUSEBUTTONUP, button=pico2d.SDL_BUTTON_LEFT)
        handle_event(release, self.game, self.view)
        motion.x = 700
        handle_event(motion, self.game, self.view)
        self.assertEqual(menu.music.volume_percent, 100)
        click_center(self.view, menu.slider)
        click_center(self.view, menu.plus_button)
        self.assertEqual(menu.music.volume_percent, 55)
        click_center(self.view, menu.minus_button)
        self.assertEqual(menu.music.volume_percent, 50)
        click_center(self.view, menu.mute_button)
        self.assertEqual(menu.music.volume_percent, 0)
        click_center(self.view, menu.mute_button)
        self.assertEqual(menu.music.volume_percent, 50)
        click_center(self.view, menu.resume_button)
        self.assertFalse(menu.visible)

    def test_title_button_clears_battle_without_exiting_main_loop(self):
        self.key()
        left, bottom, right, top = self.view.pause_menu.title_button
        event = SimpleNamespace(type=pico2d.SDL_MOUSEBUTTONDOWN, button=pico2d.SDL_BUTTON_LEFT,
                                x=(left + right) // 2, y=self.view.height - 1 - (bottom + top) // 2)
        self.assertTrue(handle_event(event, self.game, self.view))
        self.assertEqual(self.game.stage, Stage.MENU)
        self.assertIsNone(self.game.battle)
        self.assertIsNone(self.game.deployment)
        self.assertIsNone(self.game.tutorial)
        self.assertEqual(self.game.roster.selected, ())
        self.assertFalse(self.view.pause_menu.visible)

    def test_clock_repeated_pause_and_resume_do_not_double_count(self):
        self.clock.pause()
        self.time[0] += 10
        self.clock.pause()
        self.clock.resume()
        self.clock.resume()
        self.assertEqual(self.clock.now(), 100)
        self.time[0] += 2
        self.clock.pause()
        self.time[0] += 20
        self.clock.resume()
        self.assertEqual(self.clock.now(), 102)


class BackgroundMusicTests(unittest.TestCase):
    def test_preparation_fades_into_battle_without_restarting_track(self):
        lobby, battle = Mock(), Mock()
        now = [100.0]
        with patch("background_music.pico2d.audio_on", True, create=True), patch(
                "background_music.pico2d.load_music", side_effect=[lobby, battle]) as load, patch(
                "background_music.monotonic", side_effect=lambda: now[0]):
            music = BackgroundMusic()
            for _ in range(10):
                music.sync("lobby")
            lobby.repeat_play.assert_called_once()
            lobby.set_volume.assert_called_once_with(28)
            music.sync("preparation")
            lobby.stop.assert_called_once()
            battle.set_volume.assert_called_with(10)
            for _ in range(3):
                music.sync("preparation")
            music.sync("battle")
            battle.set_volume.assert_called_with(10)
            now[0] += .45
            music.sync("battle")
            middle = battle.set_volume.call_args.args[0]
            self.assertGreater(middle, 10)
            self.assertLess(middle, 28)
            now[0] += .45
            music.sync("battle")
            battle.set_volume.assert_called_with(28)
            battle.repeat_play.assert_called_once()
            music.set_volume(64)
            battle.set_volume.assert_called_with(82)
            music.toggle_mute()
            self.assertEqual(music.volume_percent, 0)
            music.toggle_mute()
            self.assertEqual(music.volume_percent, 64)
            battle.repeat_play.assert_called_once()
            music.sync("lobby")
            battle.stop.assert_called_once()
            lobby.set_volume.assert_called_with(82)
            self.assertEqual(lobby.repeat_play.call_count, 2)
            self.assertEqual(load.call_count, 2)
            music.sync(None)
            music.close()
            self.assertIsNone(music.current)
            self.assertEqual(music.tracks, {})

    def test_music_is_optional_without_audio_device(self):
        with patch("background_music.pico2d.audio_on", False, create=True), patch(
                "background_music.pico2d.load_music") as load:
            music = BackgroundMusic()
            music.sync("lobby")
            music.sync("battle")
            music.set_volume(0)
            music.close()
            load.assert_not_called()
            self.assertIsNone(music.current)

    def test_selection_and_tutorial_prepare_quietly_then_use_battle_music(self):
        game = GameController()
        for stage in (Stage.MENU, Stage.DIFFICULTY, Stage.GUIDE):
            game.stage = stage
            self.assertEqual(music_scene(game), "lobby")
        game.stage = Stage.MENU
        game.start_tutorial()
        self.assertEqual(music_scene(game), "preparation")
        game.stage = Stage.DEPLOYMENT
        self.assertEqual(music_scene(game), "preparation")
        game.stage = Stage.MOVEMENT
        game.battle = SimpleNamespace(is_over=False)
        self.assertEqual(music_scene(game), "battle")
        game.battle.is_over = True
        self.assertIsNone(music_scene(game))
        game.finish_tutorial()
        self.assertEqual(music_scene(game), "lobby")


if __name__ == "__main__":
    unittest.main()
