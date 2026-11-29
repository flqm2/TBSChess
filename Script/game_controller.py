"""시작 메뉴 → 난이도·기물 확인 → 편성·배치·전투의 화면 상태 전환."""

from enum import Enum

from ai_controller import AIController, NormalPolicy
from deployment import Deployment
from piece import Piece, Team
from prototype import Prototype
from roster import RosterSelection
from tutorial import Tutorial


class Stage(Enum):
    MENU = "시작 메뉴"
    DIFFICULTY = "난이도 선택"
    GUIDE = "기물 확인"
    SELECTION = "캐릭터 선택"
    DEPLOYMENT = "기물 배치"
    MOVEMENT = "이동 검증"


class GameController:
    def __init__(self, *, red_ai: bool = True):
        self.stage = Stage.MENU
        self.ai = AIController(NormalPolicy()) if red_ai else None
        self.roster = RosterSelection()
        self.deployment: Deployment | None = None
        self.battle: Prototype | None = None
        self.message = "난이도를 선택하거나 기물의 능력을 확인하세요."
        self.failed = False
        self.tutorial: Tutorial | None = None

    def start_tutorial(self) -> None:
        if self.stage is not Stage.MENU:
            return
        self.roster = RosterSelection()
        self.deployment = self.battle = None
        self.tutorial = Tutorial()
        self.stage = Stage.SELECTION
        self.message = "튜토리얼 · 함께할 캐릭터 4기를 선택하세요."
        self.failed = False

    def finish_tutorial(self) -> None:
        self.return_to_title()

    def return_to_title(self) -> None:
        self.__init__(red_ai=self.ai is not None)

    def open_difficulty(self) -> None:
        if self.stage is Stage.MENU:
            self.stage = Stage.DIFFICULTY
            self.message = "보통 난이도를 선택하면 캐릭터 편성을 시작합니다."

    def choose_difficulty(self, difficulty: str) -> bool:
        if self.stage is not Stage.DIFFICULTY or difficulty != "normal":
            return False
        self.stage = Stage.SELECTION
        self.message = "캐릭터 6종 중 함께할 4기를 선택하세요."
        self.failed = False
        return True

    def open_guide(self) -> None:
        if self.stage is Stage.MENU:
            self.stage = Stage.GUIDE

    def back_to_menu(self) -> None:
        if self.tutorial is not None:
            self.finish_tutorial()
            return
        if self.stage in (Stage.DIFFICULTY, Stage.GUIDE, Stage.SELECTION):
            self.stage = Stage.MENU
            self.message = "난이도를 선택하거나 기물의 능력을 확인하세요."
            self.failed = False

    def select_character(self, identifier: str) -> None:
        if self.stage is not Stage.SELECTION:
            return
        try:
            self.roster.toggle(identifier)
        except ValueError as error:
            self.message, self.failed = str(error), True
            return
        self.message = ("4기를 선택했습니다. 배치하기를 누르세요." if self.roster.ready
                        else f"선택 {len(self.roster.selected)}/4 · 캐릭터를 다시 클릭하면 해제됩니다.")
        self.failed = False

    def confirm(self) -> None:
        if self.tutorial is not None and self.tutorial.modal:
            return
        if self.stage is Stage.SELECTION:
            if not self.roster.ready:
                self.message, self.failed = "캐릭터 4기를 모두 선택하세요.", True
                return
            self.deployment = Deployment(self.roster.selected)
            self.stage = Stage.DEPLOYMENT
            self.message = "주사위로 선배치 진영을 정합니다. 이후 한 기씩 번갈아 배치합니다."
            if self.tutorial is not None:
                self.tutorial.explain_ui(self.roster.selected)
        elif self.stage is Stage.DEPLOYMENT:
            if not self.deployment.ready:
                self.message, self.failed = "주사위 결과에 따라 양측 4기를 모두 배치해야 시작할 수 있습니다.", True
                return
            self.start_battle((*self.deployment.players, *self.deployment.enemies))
        self.failed = False

    def start_battle(self, pieces: tuple[Piece, ...]) -> None:
        self.battle = (self.tutorial.begin(pieces) if self.tutorial is not None
                       else Prototype(pieces, animate_skills=True,
                                      initiative=self.deployment.initiative if self.deployment else None))
        self.stage = Stage.MOVEMENT

    def restart(self) -> bool:
        if self.stage is not Stage.MOVEMENT or not self.battle.is_over:
            return False
        self.__init__(red_ai=self.ai is not None)
        self.stage = Stage.SELECTION
        self.message = "캐릭터 6종 중 함께할 4기를 선택하세요."
        return True

    def back_to_selection(self) -> None:
        if self.stage is Stage.DEPLOYMENT:
            self.stage = Stage.SELECTION
            self.deployment = None
            self.message = "편성을 수정할 수 있습니다. 배치 위치는 다시 지정하세요."
            self.failed = False
            if self.tutorial is not None:
                self.tutorial = Tutorial()

    def select_slot(self, index: int) -> None:
        if self.stage is not Stage.DEPLOYMENT:
            return
        try:
            self.deployment.select_slot(index)
        except ValueError as error:
            self.message, self.failed = str(error), True
            return
        self.message = f"청{index + 1} {self.deployment.selected[index].name}의 배치 칸을 선택하세요."
        self.failed = False

    def place(self, cell: tuple[int, int] | None) -> None:
        if self.stage is not Stage.DEPLOYMENT or (self.tutorial is not None and self.tutorial.modal):
            return
        try:
            self.deployment.place(cell)
        except ValueError as error:
            self.message, self.failed = str(error), True
            return
        self.deployment_message()
        self.failed = False

    def complete_deployment_roll(self) -> None:
        if self.stage is Stage.DEPLOYMENT and not (self.tutorial and self.tutorial.modal):
            self.deployment.complete_roll()
            self.failed = False
            self.deployment_message()

    def place_enemy(self) -> None:
        if self.stage is not Stage.DEPLOYMENT or (self.tutorial and self.tutorial.modal):
            return
        self.deployment.place_enemy()
        self.failed = False
        self.deployment_message()

    def deployment_message(self) -> None:
        deployment = self.deployment
        if deployment.ready:
            self.message = "양측 4기 배치 완료. 전투 시작을 누르세요."
            if self.tutorial is not None:
                self.confirm()
        elif deployment.current_team is Team.RED:
            self.message = f"홍팀 {len(deployment.enemies) + 1}번째 기물을 배치하고 있습니다."
        elif deployment.current_team is Team.BLUE:
            index = deployment.active_index
            self.message = f"청{index + 1} {deployment.selected[index].name} · 왼쪽 A~D열의 빈 칸을 클릭하세요."
