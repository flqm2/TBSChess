"""실제 전투 판정과 연출을 사용하는 짧은 편성→승리 학습 시나리오."""

from board import Board
from deployment import Deployment
from piece import Job, Team
from prototype import Hit, Prototype, SkillCast
from skills import SKILLS
from turn_manager import TurnManager


class Tutorial:
    def __init__(self):
        self.step = "selection"
        self.tour_index = 0
        self.preview = None
        self.battle = None
        self.actor = None
        self.target = None
        self._history_size = 0

    @property
    def modal(self):
        return self.step in ("ui", "move_intro", "attack_intro", "kill_intro",
                             "hero_intro", "final_intro", "complete")

    @property
    def practice(self):
        return self.step in ("move", "attack", "hero", "final")

    def explain_ui(self, selected):
        deployment = Deployment(selected)
        deployment.positions[:] = [(0, 0), (1, 2), (2, 0), (3, 2)]
        deployment.enemy_positions[:] = [(5, 0), (5, 2), (7, 1), (6, 3)]
        self.preview = Prototype((*deployment.players, *deployment.enemies))
        self.preview.opening_initiative = None
        self.focus(self.preview, next(p for p in self.preview.board.pieces if p.team is Team.BLUE))
        self.step = "ui"

    @staticmethod
    def focus(battle, piece):
        """연습 단계의 주인공만 바꾼다. 일반 경기의 턴 규칙에는 관여하지 않는다."""
        round_number = battle.turns.round
        order = battle.turns.order
        index = order.index(piece)
        battle.turns = TurnManager((*order[index:], *order[:index]))
        battle.turns.round = round_number
        battle.action_mode = None
        battle.selected_skill = None
        battle._draw_turn_card()
        battle.message = f"{piece.identifier} {piece.name} 차례. 안내된 행동을 따라 하세요."
        battle.failed = False

    def begin(self, pieces):
        self.battle = battle = Prototype(pieces, animate_skills=True)
        battle.opening_initiative = None
        blue = tuple(p for p in battle.board.pieces if p.team is Team.BLUE)
        # 어떤 4기를 골라도 직접 피해를 주는 일반·영웅 스킬을 연습할 수 있다.
        self.actor = next(p for p in blue if p.character_id in ("slayer", "warrior", "archer", "mage"))
        mover = next(p for p in blue if battle.movement.destinations(p))
        self.focus(battle, mover)
        self.step = "move_intro"
        return battle

    def advance(self):
        battle = self.battle
        if self.step == "ui":
            self.tour_index += 1
            if self.tour_index == 6:
                self.step = "deployment"
                self.preview = None
        elif self.step == "move_intro":
            self._history_size = len(battle.history)
            self.step = "move"
        elif self.step == "attack_intro":
            self._prepare_first_attack()
            self.step = "attack"
        elif self.step == "kill_intro":
            self._prepare_hero()
            self.step = "hero_wait"
        elif self.step == "hero_intro":
            self.step = "hero"
        elif self.step == "final_intro":
            enemy = next(p for p in battle.board.living_pieces if p.team is Team.RED)
            enemy.current_hp = 1
            if battle.current.team is Team.RED:
                # 실제 주사위 결과를 존중하고 홍팀의 한 행동을 먼저 보여 준다.
                self.step = "final_reply"
                battle.open_attack()
                battle.click_skill(0)
                battle.click_skill(0)
            else:
                self.step = "final"

    def observe(self, *, busy):
        if busy or self.battle is None:
            return
        battle = self.battle
        if self.step == "move" and len(battle.history) > self._history_size:
            self.step = "attack_intro"
        elif self.step == "attack" and self.target.current_hp == 0:
            self.step = "kill_intro"
        elif self.step == "hero_wait":
            self.step = "hero_intro"
        elif self.step == "hero" and battle.final_battle is not None:
            self.step = "final_intro"
        elif self.step == "final_reply" and battle.current.team is Team.BLUE:
            self.step = "final"
        elif self.step == "final" and battle.winner is Team.BLUE:
            self.step = "complete"

    def allowed_skill(self, slot):
        return (self.step in ("attack", "final") and slot == 0) or (self.step == "hero" and slot == 2)

    def _place_scene(self, origin, assignments):
        """학습용 재배치. 나머지 생존 기물도 같은 진영의 서로 다른 빈 칸에 둔다."""
        battle = self.battle
        self.actor.position = origin
        occupied = {origin}
        for piece, cell in assignments:
            piece.position = cell
            occupied.add(cell)
        assigned = {p.identifier for p, _ in assignments} | {self.actor.identifier}
        for piece in battle.board.living_pieces:
            if piece.identifier in assigned:
                continue
            piece.position = next((x, y) for y in range(4) for x in range(8)
                                  if (x, y) not in occupied and battle.board.in_territory(piece.team, (x, y)))
            occupied.add(piece.position)
        self.focus(battle, self.actor)

    def _prepare_first_attack(self):
        battle, actor = self.battle, self.actor
        self.target = next(p for p in battle.board.living_pieces if p.team is Team.RED)
        normal = SKILLS[actor.character_id][0][0]
        probe = Board(())
        for y in range(4):
            for x in range(4):
                actor.position = (x, y)
                cells = tuple(c for c in normal.cells(probe, actor) if probe.in_territory(Team.RED, c))
                if cells:
                    self._place_scene((x, y), ((self.target, cells[0]),))
                    self.target.current_hp = 1
                    self.target.passive_used = True
                    return
        raise ValueError("튜토리얼의 첫 공격을 배치할 수 없습니다.")

    def _hero_layout(self, victim, survivor):
        actor = self.actor
        _, upgraded, hero = SKILLS[actor.character_id]
        normal_board, final_board = Board(()), Board(())
        final_board.boundary_open = True
        for y in range(4):
            for x in range(4):
                actor.position = origin = (x, y)
                hero_cells = tuple(c for c in hero.cells(normal_board, actor)
                                   if normal_board.in_territory(Team.RED, c))
                final_cells = tuple(c for c in upgraded[0].cells(final_board, actor)
                                    if final_board.in_territory(Team.RED, c) and c not in hero_cells)
                if hero_cells and final_cells:
                    self._place_scene(origin, ((victim, hero_cells[0]), (survivor, final_cells[0])))
                    return
        raise ValueError("영웅 스킬과 최종전 공격을 배치할 수 없습니다.")

    def _prepare_hero(self):
        battle, actor = self.battle, self.actor
        red = tuple(p for p in battle.board.living_pieces if p.team is Team.RED)
        survivor = next(p for p in red if p.job is Job.MELEE)
        victim = next(p for p in red if p is not survivor)
        self._hero_layout(victim, survivor)
        # 긴 전투를 생략하되 사망·피격·영웅화 판정과 모션은 기존 기능을 사용한다.
        casualties = tuple(p for p in battle.board.living_pieces
                           if (p.team is Team.BLUE and p is not actor)
                           or (p.team is Team.RED and p not in (victim, survivor)))
        hits = []
        for piece in casualties:
            piece.passive_used, piece.shield = True, False
            source = actor if piece.team is Team.RED else survivor
            result = battle._hit(source, piece, piece.max_hp * 100, set())
            hits.append(Hit(piece.identifier, piece.position, result.damage))
        battle._record_casts([SkillCast(tuple(p.position for p in casualties), tuple(hits))])
        battle._update_survivors()
        victim.current_hp = 1
        victim.passive_used = survivor.passive_used = True
        self.target = victim
        self.focus(battle, actor)

