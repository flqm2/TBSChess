"""겜블러 상자의 낙하·폭발·순간이동을 모델의 판정 시점과 연결한다."""


class BoxEffects:
    def __init__(self, sheets):
        self.sheets = sheets
        self.step = None
        self.started = 0.0

    def sync(self, battle, now):
        if battle.pending_box_step is not self.step:
            self.step = battle.pending_box_step
            self.started = now

    def update(self, battle, now):
        self.sync(battle, now)
        step = self.step
        if step is None:
            return
        age = now - self.started
        delay = 0.3 if step.spawn else 0.0
        if age >= delay + 0.1:
            battle.apply_box_impact()
        duration = delay + (0.5 if step.destination is not None else 0.3)
        if age >= duration:
            battle.complete_box_step()
            self.sync(battle, now)

    def draw_box(self, cell, frame, cell_bounds):
        left, bottom, right, top = cell_bounds(cell)
        height = (top - bottom) * 1.65
        self.sheets.draw("gambler_box", frame, (left + right) / 2,
                         bottom + 22 + (440 - 256) / 512 * height, height, height)

    def draw(self, battle, now, cell_bounds):
        step = self.step
        for box in battle.boxes:
            if box.owner.current_hp > 0 and box.ready and (step is None or step.box is not box):
                self.draw_box(box.cell, 7, cell_bounds)
        if step is None or step.box.owner.current_hp == 0:
            return
        age = now - self.started
        if step.spawn and age < 0.3:
            self.draw_box(step.box.cell, min(2, int(age * 10)), cell_bounds)
            return
        t = age - (0.3 if step.spawn else 0)
        if t < 0.2:
            self.draw_box(step.box.cell, 3 + min(1, int(t * 10)), cell_bounds)
        elif t < 0.3:
            self.draw_box(step.box.cell, 5, cell_bounds)
        elif step.destination is not None:
            self.draw_box(step.destination, 6 + min(1, int((t - 0.3) * 10)), cell_bounds)
