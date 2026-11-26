"""같은 게임 창 위의 단계별 안내·UI 강조·허용 입력 표시."""

from prototype import ActionMode


class TutorialOverlay:
    next_button = (1160, 414, 1438, 468)
    exit_button = (1735, 864, 1908, 920)
    tour_pages = (
        ("양쪽 기물의 체력", ("상단 왼쪽은 청팀, 오른쪽은 홍팀의 체력입니다.",
                          "체력이 0이면 쓰러지고 이후 차례에서 제외됩니다."),
         ((88, 925, 582, 1062), (1332, 925, 1836, 1062))),
        ("라운드와 선후공", ("중앙 숫자는 현재 라운드입니다. 주사위의 높은 수가 선공입니다.",
                          "최종전에서는 매 라운드 주사위를 다시 굴립니다."),
         ((755, 932, 1165, 1060),)),
        ("차례 확인", ("오른쪽 초상화는 위에서부터 실제 행동 순서입니다.",
                     "현재 기물 위 삼각형도 확인하세요. 기절한 차례는 건너뜁니다."),
         ((1750, 212, 1892, 850),)),
        ("공격과 이동", ("공격 또는 이동 중 한 행동을 하면 차례가 끝납니다.",
                       "공격 → 스킬 한 번 클릭으로 범위 확인 → 다시 클릭하여 발동합니다.",
                       "이동 → 초록색 칸 클릭으로 이동합니다. 뒤로가기는 차례를 쓰지 않습니다."),
         ((454, 83, 1732, 234),)),
        ("프로필·패시브·도움말", ("왼쪽 아래는 현재 기물의 정보입니다.",
                              "패시브에 마우스를 올리면 효과를, 오른쪽 아래 ?는 공격 범위를 보여줍니다."),
         ((88, 85, 440, 250), (1822, 16, 1898, 86))),
        ("이제 직접 배치하세요", ("상단에서 배치할 기물을 고르고 왼쪽 A~D열의 빈 칸을 클릭하세요.",
                             "다른 기물이 있는 칸에는 놓을 수 없습니다. 배치한 기물도 다시 옮길 수 있습니다.",
                             "중앙 경계는 최종전까지 넘을 수 없습니다. 4기를 놓으면 연습을 시작합니다."),
         ((88, 929, 1728, 981), (407, 301, 980, 825))),
    )

    @classmethod
    def click(cls, view, tutorial, x, screen_y):
        if view.button_hit(cls.exit_button, x, screen_y):
            view.controller.finish_tutorial()
            cls.reset_view(view)
            return True
        if not tutorial.modal:
            return False
        if view.button_hit(cls.next_button, x, screen_y):
            if tutorial.step == "complete":
                view.controller.finish_tutorial()
                cls.reset_view(view)
            else:
                tutorial.advance()
        return True

    @staticmethod
    def reset_view(view):
        view.game = None
        view.help_overlay = None
        view.hover = None
        view._selection_started.clear()

    @staticmethod
    def page(tutorial):
        battle = tutorial.battle
        actor = tutorial.actor
        if tutorial.step == "ui":
            title, lines, highlights = TutorialOverlay.tour_pages[tutorial.tour_index]
            return f"화면 안내 {tutorial.tour_index + 1}/6 · {title}", lines, highlights, "다음"
        pages = {
            "move_intro": ("직접 이동해 보기", (
                f"먼저 {battle.current.name}의 차례입니다. 머리 위 삼각형을 확인하세요.",
                "이동 버튼을 누르고 표시된 초록색 칸 중 하나를 클릭하세요.",
                "이번 연습에서는 상대가 기다립니다. 안내된 행동을 편하게 따라 해 보세요."), "이동 연습 시작"),
            "attack_intro": ("이동 완료 · 이제 적을 공격하세요", (
                "이동 한 번으로 차례가 끝났습니다. 이번에는 공격을 연습합니다.",
                f"빠른 연습을 위해 {actor.name}와 체력이 낮은 적을 공격 가능한 위치에 배치합니다.",
                "공격을 누른 뒤 첫 번째 스킬을 두 번 클릭하세요. 파란 칸이 실제 공격 범위입니다."), "공격 연습 시작"),
            "kill_intro": ("첫 처치 성공", (
                "쓰러진 기물은 보드에서 사라지고 더 이상 차례를 받지 않습니다.",
                "이제 중간 전투를 짧게 생략해 아군 1기와 적 2기만 남겨 보겠습니다.",
                "사망 연출이 끝나면 마지막 아군이 영웅화하는 모습을 확인하세요."), "영웅화 보기"),
            "hero_intro": (f"{actor.name} 영웅화", (
                "자기 진영의 마지막 생존 기물은 영웅화합니다. 최대 체력이 30% 증가합니다.",
                "기본 스킬이 강화되고 세 번째 영웅 스킬이 열립니다.",
                "공격 → 세 번째 스킬을 두 번 클릭하세요. 사용 후 다음 라운드는 잠깁니다."), "영웅 스킬 사용"),
            "final_intro": ("최종전 · 마지막 1 대 1", (
                "양측에 1기씩 남으면 중앙 차단막이 해제된 뒤 주사위를 굴립니다.",
                f"이번 선공은 {battle.current.team.value}입니다. 매 라운드 다시 굴리며 적 진영에도 이동할 수 있습니다.",
                "원거리·조커의 사거리가 짧아지고, 6라운드부터 양측이 최대 체력의 10%씩 잃습니다.",
                "연습용 적 체력을 낮춥니다. 홍팀이 선공이면 공격을 기다린 뒤 첫 스킬로 마무리하세요."), "최종전 시작"),
            "complete": ("승리! 튜토리얼 완료", (
                "기물 선택 → 배치 → 이동 → 공격 → 처치 → 영웅화 → 최종전을 모두 진행했습니다.",
                "실제 경기에서는 상대도 매 차례 행동합니다. 공격 범위와 다음 차례를 함께 확인하세요.",
                "시작 메뉴의 난이도 선택 → 보통에서 본 경기를 시작할 수 있습니다."), "메뉴로 돌아가기"),
        }
        title, lines, button = pages[tutorial.step]
        return title, lines, (), button

    @classmethod
    def draw(cls, view, tutorial):
        if tutorial.modal:
            title, lines, highlights, button = cls.page(tutorial)
            view.dim()
            for bounds in highlights:
                cls.outline(view, bounds)
            view.rectangle((440, 390, 1480, 742), (23, 33, 47))
            view.rectangle((440, 390, 1480, 742), view.accent, False)
            view.label(478, 700, title, 26, view.accent)
            for index, line in enumerate(lines):
                view.label(478, 646 - index * 39, line, 20)
            view.label(478, 440, "튜토리얼 · 다음 버튼으로 진행", 18, view.muted)
            view.draw_action_button(cls.next_button, button, view.blue, 20)
        else:
            hints = {
                "selection": "함께할 캐릭터 4기를 선택한 뒤 배치하기를 누르세요.",
                "deployment": "A~D열의 빈 칸에 4기를 배치하세요. 마지막 기물을 놓으면 연습이 시작됩니다.",
                "move": "이동을 누르고 초록색 칸을 클릭하세요. 경계와 다른 기물은 통과할 수 없습니다.",
                "attack": "공격 → 첫 번째 스킬 클릭으로 범위 확인 → 같은 스킬을 다시 클릭해 적을 처치하세요.",
                "hero_wait": "중간 전투를 짧게 진행하고 있습니다. 사망과 영웅화 연출을 확인하세요.",
                "hero": "공격 → 세 번째 영웅 스킬을 두 번 클릭해 사용하세요.",
                "final_reply": "홍팀 선공 · 상대의 공격이 끝나면 청팀 차례입니다.",
                "final": "공격 → 첫 번째 스킬을 두 번 클릭해 마지막 적을 처치하세요.",
            }
            view.rectangle((410, 844, 1630, 902), (23, 33, 47), alpha=242)
            view.rectangle((410, 844, 1630, 902), view.accent, False)
            view.label(430, 873, "튜토리얼  ·  " + hints[tutorial.step], 18, view.accent)
            if tutorial.practice:
                battle = tutorial.battle
                if battle.action_mode is None:
                    bounds = view.move_button if tutorial.step == "move" else view.attack_button
                    cls.outline(view, bounds)
                elif battle.action_mode is ActionMode.ATTACK:
                    cls.outline(view, view.skill_bounds(2 if tutorial.step == "hero" else 0))
        view.draw_action_button(cls.exit_button, "학습 종료", view.muted, 20)

    @staticmethod
    def outline(view, bounds):
        left, bottom, right, top = bounds
        for inset in range(3):
            view.rectangle((left - inset, bottom - inset, right + inset, top + inset), view.accent, False)
