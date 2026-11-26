"""짧은 효과음의 캐시와 실제 전투 변화에 따른 한 번 재생."""

from time import monotonic

from pico2d import pico2d


class SoundEffects:
    attack_sounds = {"slayer": "slash", "assassin": "slash", "warrior": "slam",
                     "archer": "arrow", "mage": "magic", "cardmaster": "magic"}

    def __init__(self, directory):
        self.directory = directory
        self.clips = {}
        self._played_at = {}
        self._battle = None
        self._cast = None
        self._attack = None
        self._pending = None
        self._hp = {}
        self._positions = {}
        self._dead = set()

    def play(self, name):
        if not getattr(pico2d, "audio_on", False):
            return
        now = monotonic()
        if now - self._played_at.get(name, -1) < 0.05:
            return
        if name not in self.clips:
            clip = pico2d.load_wav(str(self.directory / f"{name}.wav"))
            clip.set_volume(52 if name == "hero" else 64)
            self.clips[name] = clip
        self.clips[name].play()
        self._played_at[name] = now

    def sync(self, battle):
        fresh = battle is not self._battle
        if fresh:
            self._battle = battle
            self._cast = self._attack = None
            self._pending = None
            self._hp = {piece.identifier: piece.current_hp for piece in battle.board.pieces}
            self._positions = {piece.identifier: piece.position for piece in battle.board.pieces}
            self._dead = set()
        pieces = {piece.identifier: piece for piece in battle.board.pieces}
        cast, pending = battle.last_cast, battle.pending_skill
        new_cast = cast is not None and cast is not self._cast
        hit_death = False
        passive_heal = False
        if new_cast:
            caster = pieces.get(cast.caster_id)
            attack = pending if pending is not None else self._pending
            # 한 궁극기의 여러 타격 묶음은 공격음을 반복하지 않고 피격음만 낸다.
            if caster is not None and (attack is None or attack is not self._attack):
                name = "hero" if attack is not None and attack.hero_skill else self.attack_sounds.get(caster.character_id)
                if name is not None:
                    self.play(name)
                self._attack = attack
            if any(hit.damage > 0 or hit.mark_executed for hit in cast.hits):
                self.play("hit")
            hit_death = any(pieces[hit.piece_id].current_hp <= 0 and hit.piece_id not in self._dead for hit in cast.hits)
            passive_heal = any(hit.passive_triggered and pieces[hit.piece_id].current_hp > 0
                               and pieces[hit.piece_id].character_id in ("slayer", "cardmaster") for hit in cast.hits)
        hp = {key: piece.current_hp for key, piece in pieces.items()}
        if passive_heal or any(value > self._hp.get(key, value) for key, value in hp.items()):
            self.play("heal")
        if hit_death or any(value <= 0 < self._hp.get(key, value) for key, value in hp.items()):
            self.play("death")
        positions = {key: piece.position for key, piece in pieces.items()}
        if not fresh and positions != self._positions and not new_cast:
            self.play("move")
        self._dead = {key for key, value in hp.items() if value <= 0}
        self._hp, self._positions, self._cast = hp, positions, cast
        self._pending = pending

    def close(self):
        self.clips.clear()
