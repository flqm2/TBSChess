"""경기장 석재·청색 수정·금속 장식에 맞춘 공통 UI 그리기."""


class ArenaTheme:
    background = (21, 32, 31)
    text = (242, 236, 215)
    muted = (171, 181, 166)
    gold = (218, 188, 117)
    rim = (118, 111, 83)
    blue = (108, 199, 220)
    red = (227, 132, 117)

    @staticmethod
    def blend(a, b, amount):
        return tuple(round(x + (y - x) * amount) for x, y in zip(a, b))

    @classmethod
    def panel(cls, view, bounds, accent=None, *, selected=False, enabled=True, button=False):
        l, b, r, t = bounds
        accent = accent or cls.rim
        view.rectangle((l + 4, b - 5, r + 4, t - 5), (8, 17, 17), alpha=150)
        view.rectangle(bounds, (12, 23, 23))
        view.rectangle((l + 1, b + 1, r - 1, t - 1), cls.blend(cls.rim, accent, .6 if selected else .15))
        view.rectangle((l + 3, b + 3, r - 3, t - 3), (32, 43, 40))
        top = (61, 75, 65) if button else (44, 61, 55)
        bottom = (30, 44, 40) if button else (24, 38, 36)
        if selected:
            top = cls.blend(top, accent, .17)
            bottom = cls.blend(bottom, accent, .08)
        if not enabled:
            top, bottom = (43, 48, 43), (29, 35, 33)
        height = max(1, t - b - 10)
        bands = min(16, max(1, height // 5))
        for i in range(bands):
            y0 = b + 5 + height * i // bands
            y1 = b + 5 + height * (i + 1) // bands
            view.rectangle((l + 5, y0, r - 5, y1), cls.blend(bottom, top, i / max(1, bands - 1)))
        view.rectangle((l + 4, t - 5, r - 4, t - 4), (147, 144, 109))
        view.rectangle((l + 4, b + 4, r - 4, b + 5), (12, 25, 25))
        # A narrow inner engraving and short brass corner brackets, rather than a flat box.
        if t - b > 68:
            view.rectangle((l + 9, b + 9, r - 9, t - 9), (84, 96, 79), False, alpha=90)
        if t - b > 120 and r - l > 250:
            for y in range(b + 27, t - 15, 41):
                view.rectangle((l + 14, y, r - 14, y + 1), (166, 174, 140), alpha=9)
        color = accent if enabled and selected else cls.rim
        for x, sx in ((l + 4, 1), (r - 4, -1)):
            for y, sy in ((b + 4, 1), (t - 4, -1)):
                xa, xb = sorted((x, x + sx * 14))
                ya, yb = sorted((y, y + sy * 14))
                view.rectangle((xa, min(y, y + sy * 2), xb, max(y, y + sy * 2)), color)
                view.rectangle((min(x, x + sx * 2), ya, max(x, x + sx * 2), yb), color)
        if selected:
            view.rectangle((l + 5, b + 17, l + 7, t - 17), accent)

    @classmethod
    def crystal(cls, view, x, y, radius, color=None):
        color = color or cls.blue
        for offset in range(-radius, radius + 1, 2):
            width = max(1, round((radius - abs(offset)) * .53))
            tone = cls.blend(color, (245, 246, 214), .36 if offset > 0 else .04)
            view.rectangle((x - width, y + offset, x + width, y + offset + 1), tone)
        view.rectangle((x - 1, y - radius + 4, x + 1, y + radius - 4), cls.text, alpha=130)

    @classmethod
    def rule(cls, view, left, right, y, color=None):
        color = color or cls.rim
        center = (left + right) // 2
        view.rectangle((left, y, center - 11, y + 1), color)
        view.rectangle((center + 11, y, right, y + 1), color)
        cls.crystal(view, center, y, 7, color)

    @classmethod
    def button(cls, view, bounds, title, accent, size, enabled=True):
        pointer = getattr(view, "_pointer", None)
        l, b, r, t = bounds
        hovered = enabled and pointer is not None and l <= pointer[0] <= r and b <= pointer[1] <= t
        cls.panel(view, bounds, accent, selected=hovered, enabled=enabled, button=True)
        if hovered:
            view.rectangle((l + 8, b + 8, r - 8, t - 8), accent, False, alpha=180)
        view.centered_label((l + r) // 2, (b + t) // 2 + 1, title, size,
                            cls.text if enabled else cls.muted)
