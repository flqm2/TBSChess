"""매 경기 새 편성과 주사위 선배치, 선택 순서에 따른 한 기씩 교대 배치."""

from collections.abc import Sequence
import random
from board import Board
from cards import CARD_SKILLS
from character_data import CHARACTERS, CharacterDefinition
from initiative import InitiativeRoll, roll_initiative
from piece import Job, Piece, Team
from skills import SKILLS


class Deployment:
    def __init__(self, selected: Sequence[CharacterDefinition], *,
                 initiative: InitiativeRoll | None = None, rng=None):
        if len(selected) != 4 or len({c.identifier for c in selected}) != 4:
            raise ValueError("서로 다른 캐릭터 4기를 먼저 선택해야 합니다.")
        self.selected = tuple(selected)
        self.rng = rng if rng is not None else random
        enemies = [c for c in CHARACTERS if c.job is Job.MELEE]
        enemies += [self.rng.choice([c for c in CHARACTERS if c.job is job])
                    for job in (Job.RANGED, Job.JOKER)]
        self.rng.shuffle(enemies)
        self.enemy_selected = tuple(enemies)
        self.positions = [None] * 4
        self.enemy_positions = [None] * 4
        self.initiative = initiative or roll_initiative()
        self.roll_pending = True

    @property
    def count(self) -> int:
        return sum(c is not None for c in (*self.positions, *self.enemy_positions))

    @property
    def ready(self) -> bool:
        return not self.roll_pending and self.count == 8

    @property
    def current_team(self) -> Team | None:
        if self.roll_pending or self.count == 8:
            return None
        first = self.initiative.first_team
        return first if self.count % 2 == 0 else (Team.RED if first is Team.BLUE else Team.BLUE)

    @property
    def active_index(self) -> int:
        return min(sum(c is not None for c in self.positions), 3)

    @property
    def order(self):
        first = self.initiative.first_team
        second = Team.RED if first is Team.BLUE else Team.BLUE
        return tuple((team, index, (self.selected if team is Team.BLUE else self.enemy_selected)[index])
                     for index in range(4) for team in (first, second))

    @property
    def players(self) -> tuple[Piece, ...]:
        return tuple(c.create_piece(Team.BLUE, i + 1, cell)
                     for i, (c, cell) in enumerate(zip(self.selected, self.positions)) if cell is not None)

    @property
    def enemies(self) -> tuple[Piece, ...]:
        return tuple(c.create_piece(Team.RED, i + 1, cell)
                     for i, (c, cell) in enumerate(zip(self.enemy_selected, self.enemy_positions)) if cell is not None)

    @property
    def board(self) -> Board:
        return Board((*self.players, *self.enemies))

    def complete_roll(self) -> None:
        self.roll_pending = False

    def select_slot(self, index: int) -> None:
        if not 0 <= index < 4 or index != self.active_index or self.positions[index] is not None:
            raise ValueError("선택한 순서대로 배치합니다. 이미 놓은 기물은 옮길 수 없습니다.")

    def place(self, cell: tuple[int, int] | None) -> None:
        if self.current_team is not Team.BLUE:
            raise ValueError("주사위 결과를 기다리거나 홍팀 배치가 끝난 뒤 놓으세요.")
        board = self.board
        if cell is None or not board.contains(cell):
            raise ValueError("보드 안의 칸을 선택하세요.")
        if not board.in_territory(Team.BLUE, cell):
            raise ValueError("플레이어는 왼쪽 A~D열에만 배치할 수 있습니다.")
        if board.piece_at(cell) is not None:
            raise ValueError("다른 기물이 있는 칸에는 배치할 수 없습니다.")
        self.positions[self.active_index] = cell

    def place_enemy(self) -> Piece:
        if self.current_team is not Team.RED:
            raise ValueError("홍팀 배치 차례가 아닙니다.")
        index = len(self.enemies)
        character = self.enemy_selected[index]
        board = self.board
        preferred = {"slayer": 4, "warrior": 5, "archer": 7, "mage": 7,
                     "assassin": 6, "cardmaster": 6}[character.identifier]
        threats = {cell for blue in board.pieces if blue.team is Team.BLUE
                   for skill in (SKILLS[blue.character_id][0] if blue.character_id in SKILLS
                                 else tuple(variants[0] for variants in CARD_SKILLS.values()))
                   for cell in skill.cells(board, blue)}
        def score(cell):
            # 역할에 맞는 열과 공개된 상대 사거리를 고려하며 유사한 후보 안에서 변화를 준다.
            return (-abs(cell[0] - preferred) * 3 - int(cell in threats) * 3
                    + int(cell[1] in (1, 2)) + self.rng.uniform(0, 4))
        cells = [(x, y) for x in range(4, 8) for y in range(4) if board.piece_at((x, y)) is None]
        self.enemy_positions[index] = max(cells, key=score)
        return self.enemies[-1]
