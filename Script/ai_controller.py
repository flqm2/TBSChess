"""노멀 난이도의 행동 평가와 홍팀 차례 실행."""

from collections import deque
from copy import copy
from dataclasses import dataclass

from board import Board
from cards import CARD_SKILLS, MAGIC_BOX, Suit
from passives import attack_damage, protected_pieces
from piece import Piece, Team
from prototype import Prototype
from skills import Cell, Effect, SKILLS, Skill


@dataclass(frozen=True)
class AIAction:
    skill_slot: int | None = None
    destination: Cell | None = None
    target_cell: Cell | None = None


class NormalPolicy:
    label = "노멀"

    def __init__(self):
        self._battle = None
        self._recent = {}

    def choose(self, battle: Prototype) -> AIAction:
        piece = battle.current
        if self._battle is not battle:
            self._battle, self._recent = battle, {}
        recent = self._recent.setdefault(piece.identifier, deque(maxlen=4))
        recent.append(piece.position)
        available = tuple((slot, skill) for slot, skill in enumerate(battle.skills)
                          if battle.skill_unavailable(slot) is None)
        # 명중 가능한 공격을 먼저 쓴다. 아군 피해가 더 큰 무작위 공격은 제외한다.
        attacks = [(self.attack_score(battle, battle.board, piece, skill) or 0, slot)
                   for slot, skill in available if skill.damage > 0 and skill.effect is not Effect.MAGIC_BOX]
        if attacks and max(attacks)[0] > 0:
            return AIAction(skill_slot=max(attacks)[1])
        for slot, skill in available:
            if skill.effect in (Effect.HEAL_ALLIES, Effect.HEAL_STRIKE):
                allies = (battle.board.piece_at(c) for c in skill.cells(battle.board, piece))
                targets = (piece,) if skill.effect is Effect.HEAL_STRIKE else tuple(
                    p for p in allies if p is not None and p.team is piece.team and p is not piece)
                if any(p.current_hp < p.max_hp for p in targets):
                    return AIAction(skill_slot=slot)
            elif skill.effect in (Effect.SWAP, Effect.TELEPORT):
                target, gain = self.best_card_target(battle, skill)
                if target is not None and gain > 4:
                    return AIAction(skill_slot=slot, target_cell=target)
            elif skill.effect is Effect.EMPOWER and not piece.empowered_mark:
                if self.risk(battle, battle.board, piece) < piece.current_hp * .5:
                    return AIAction(skill_slot=slot)
            elif skill.effect is Effect.MAGIC_BOX:
                if (not any(box.owner is piece for box in battle.boxes)
                        and any(p.team is not piece.team and p.position[1] == piece.position[1]
                                for p in battle.board.living_pieces)):
                    return AIAction(skill_slot=slot)
        # 쓸모없는 하트·클로버 대신 새 카드로 공격 기회를 얻는다.
        if piece.character_id == "cardmaster" and battle.card_draw.suit in (Suit.HEART, Suit.CLUB):
            if any(skill.effect is Effect.REDRAW for _, skill in available):
                return AIAction(skill_slot=1)

        values = self.movement_values(battle)
        baseline = values[piece.position]
        moves = [(value - 4 - 4 * recent.count(cell), cell)
                 for cell, value in values.items() if cell in battle.legal_moves]
        if moves:
            value, destination = max(moves)
            if value > baseline + 2:
                return AIAction(destination=destination)
        return AIAction()

    @staticmethod
    def project(board: Board, piece: Piece, cell: Cell, *, swap=False) -> tuple[Board, Piece]:
        projected = Board(copy(p) for p in board.living_pieces)
        projected.boundary_open = board.boundary_open
        mover = next(p for p in projected.pieces if p.identifier == piece.identifier)
        occupant = projected.piece_at(cell)
        if swap and occupant is not None and occupant is not mover:
            occupant.position = mover.position
        mover.position = cell
        projected.refresh_facing()
        return projected, mover

    def position_value(self, battle: Prototype, board: Board, piece: Piece) -> tuple[float, int]:
        attacks = tuple(skill for skill in self.known_attacks(piece, battle.turns.round)
                        if skill.damage > 0 and skill.effect is not Effect.MAGIC_BOX)
        attack = max((self.attack_score(battle, board, piece, skill) or 0 for skill in attacks), default=0)
        cells = {cell for skill in attacks for cell in skill.cells(board, piece)}
        enemies = tuple(p for p in board.living_pieces if p.team is not piece.team)
        gap = min((abs(c[0] - p.position[0]) + abs(c[1] - p.position[1])
                   for c in cells for p in enemies), default=board.columns + board.rows)
        aura = 0
        if piece.character_id == "warrior":
            aura = 4 * sum(p.team is piece.team and p is not piece
                           and max(abs(p.position[0] - piece.position[0]),
                                   abs(p.position[1] - piece.position[1])) <= 1 for p in board.living_pieces)
        return attack * .8 - self.risk(battle, board, piece) * .9 - gap * 8 + aura, gap

    def movement_values(self, battle: Prototype) -> dict[Cell, float]:
        """점유·직업 이동을 지키는 경로로 공격 위치에 접근한다. 현재 위치도 같은 기준으로 평가한다."""
        piece, board = battle.current, battle.board
        occupied = {p.position for p in board.living_pieces if p is not piece}
        nodes, edges = {piece.position}, {}
        queue = deque(nodes)
        while queue:
            cell = queue.popleft()
            neighbors = tuple((cell[0] + dx, cell[1] + dy) for dx, dy in piece.job.directions
                              if board.allows_movement(piece.team, (cell[0] + dx, cell[1] + dy))
                              and (cell[0] + dx, cell[1] + dy) not in occupied)
            edges[cell] = neighbors
            for neighbor in neighbors:
                if neighbor not in nodes:
                    nodes.add(neighbor)
                    queue.append(neighbor)
        evaluated = {cell: self.position_value(battle, *self.project(board, piece, cell)) for cell in nodes}
        closest = min(gap for _, gap in evaluated.values())
        # 여러 이동이 필요한 경우에도 적의 몸이 아니라 실제 스킬 사거리까지의 경로를 따른다.
        distance = {cell: 0 for cell, (_, gap) in evaluated.items() if gap == closest}
        queue = deque(distance)
        while queue:
            cell = queue.popleft()
            for neighbor in edges[cell]:
                if neighbor not in distance:
                    distance[neighbor] = distance[cell] + 1
                    queue.append(neighbor)
        # 경로 길이로 접근성을 평가하므로 직선 거리 감점은 중복하지 않는다.
        return {cell: value + gap * 8 - distance[cell] * 12 for cell, (value, gap) in evaluated.items()}

    def best_card_target(self, battle: Prototype, skill: Skill) -> tuple[Cell | None, float]:
        piece, board = battle.current, battle.board
        baseline = self.position_value(battle, board, piece)[0]
        best = None, float("-inf")
        for cell in skill.cells(board, piece):
            projected, mover = self.project(board, piece, cell, swap=skill.effect is Effect.SWAP)
            gain = self.position_value(battle, projected, mover)[0] - baseline
            ally = board.piece_at(cell)
            if ally is not None:
                moved_ally = next(p for p in projected.pieces if p.identifier == ally.identifier)
                gain += self.position_value(battle, projected, moved_ally)[0] - self.position_value(battle, board, ally)[0]
            if gain > best[1]:
                best = cell, gain
        return best

    def attack_score(self, battle: Prototype, board: Board, caster: Piece, skill: Skill) -> float | None:
        cells = skill.cells(board, caster)
        targets = tuple(board.piece_at(cell) for cell in cells)
        enemies = tuple(target for target in targets if target is not None and target.team is not caster.team)
        if not enemies:
            return None
        protected = protected_pieces(board)
        score = sum(self.hit_score(battle, caster, target, skill, protected) for target in enemies)
        if skill.effect is Effect.RANDOM_MARK:
            allies = (target for target in targets if target is not None and target.team is caster.team)
            score -= sum(self.hit_score(battle, caster, target, skill, protected) for target in allies)
            score /= len(cells)
        return score

    def risk(self, battle: Prototype, board: Board, piece: Piece) -> float:
        protected = protected_pieces(board)
        acted = {other.identifier for other in battle.turns.acted}
        score = 0.0
        for enemy in board.living_pieces:
            if enemy.team is piece.team or enemy.stunned:
                continue
            round_number = battle.turns.round + int(enemy.identifier in acted)
            threats = []
            for skill in self.known_attacks(enemy, round_number):
                cells = skill.cells(board, enemy)
                if skill.damage > 0 and piece.position in cells:
                    value = self.hit_score(battle, enemy, piece, skill, protected)
                    threats.append(value / len(cells) if skill.effect is Effect.RANDOM_MARK else value)
            score += max(threats, default=0)
        for box in battle.boxes:
            if (box.owner.team is not piece.team and box.owner.current_hp > 0
                    and piece.position == box.cell
                    and board.in_territory(piece.team, piece.position)):
                score += box.damage
        return score

    @staticmethod
    def known_attacks(piece: Piece, round_number: int) -> tuple[Skill, ...]:
        if piece.character_id == "cardmaster":
            # 다음 카드의 실제 값은 아직 알 수 없으므로 가능한 공격 범위를 사용한다.
            cards = tuple(variants[int(piece.hero)] for variants in CARD_SKILLS.values())
            return cards + ((MAGIC_BOX,) if piece.hero_skill_available(round_number) else ())
        entry = SKILLS.get(piece.character_id)
        if entry is None:
            return ()
        basic = entry[int(piece.hero)]
        return (*basic, entry[2]) if piece.hero_skill_available(round_number) else basic

    @staticmethod
    def hit_score(battle: Prototype, caster: Piece, target: Piece, skill: Skill, protected: set[str]) -> int:
        if target.shield:
            return 12
        damage = attack_damage(caster, target, skill.damage, protected)
        marks = 0
        if skill.effect in (Effect.MARK, Effect.RANDOM_MARK):
            marks = target.marks.get(caster.identifier, 0) + 1 + int(caster.empowered_mark)
        if damage >= target.current_hp or marks >= 3:
            if target.character_id == "cardmaster" and not target.passive_used:
                return target.current_hp + 25
            return target.current_hp + 80
        score = damage + (8 * marks)
        if skill.effect is Effect.STUN and not target.stunned:
            if battle.final_battle is None or not battle.final_battle.stun_immune(target):
                score += 24
        return score


class AIController:
    action_delay = 0.55

    def __init__(self, policy: NormalPolicy):
        self.policy = policy
        self._turn = None
        self._action = AIAction()
        self._ready_at = 0.0

    @staticmethod
    def owns_turn(battle: Prototype) -> bool:
        return not battle.is_over and battle.current.team is Team.RED

    def update(self, battle: Prototype, now: float) -> None:
        if battle.revival_pending is not None:
            if battle.revival_pending.team is Team.RED:
                battle.choose_revival_card(Suit.DIAMOND)
            return
        if not self.owns_turn(battle):
            return
        if battle.pending_skill is not None or battle.final_opening_pending or battle.pending_box_step is not None:
            return
        if battle.card_target_pending:
            turn = battle, battle.turns.round, battle.turns.index
            target = self._action.target_cell if turn == self._turn and not battle.redraw_pending else None
            if target not in battle.skill_preview:
                target, _ = self.policy.best_card_target(battle, battle.skills[0])
            if target is not None:
                battle.choose_card_target(target)
            return
        if battle.redraw_pending:
            return

        turn = battle, battle.turns.round, battle.turns.index
        if turn != self._turn:
            self._turn = turn
            self._action = self.policy.choose(battle)
            self._ready_at = now + self.action_delay
            if self._action.skill_slot is not None:
                battle.open_attack()
                battle.click_skill(self._action.skill_slot)
            elif self._action.destination is not None:
                battle.open_movement()
            return
        if now < self._ready_at:
            return
        if self._action.skill_slot is not None:
            battle.click_skill(self._action.skill_slot)
        elif self._action.destination is not None:
            battle.try_move(self._action.destination)
        else:
            # 플레이어 턴 넘김 버튼은 추가하지 않는다. AI가 안전한 위치를 유지하며 차례를 끝낸다.
            battle._finish_action("대기 · 현재 위치 유지")
