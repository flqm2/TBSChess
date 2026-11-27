"""기물별 30종 효과음·시전별 중복 방지·실제 연출 시점의 음향 재생."""

from array import array
from ctypes import create_string_buffer
from io import BytesIO
from time import monotonic
import sys
import wave

from pico2d import pico2d


class SoundEffects:
    skill_sounds = {
        "slayer": ("slayer/skill1_swing", "slayer/skill2_thrust", "slayer/hero_greatsword"),
        "warrior": ("warrior/skill1_crush", "warrior/skill2_sweep", "warrior/hero_flail"),
        "archer": ("archer/skill1_backshot", "archer/skill2_multishot", "archer/hero_arrow_rain"),
        "mage": ("mage/skill1_lightning", "mage/skill2_fireball", "mage/hero_dragon_breath"),
        "assassin": ("assassin/skill1_strike", "assassin/skill2_flurry", "assassin/hero_empower"),
        "cardmaster": ("cardmaster/skill1_card_throw", "cardmaster/skill2_shuffle", "cardmaster/hero_magic_box"),
    }
    card_sounds = {"heart": "heart_heal", "spade": "spade_burst",
                   "club": "club_sparkle", "diamond": "diamond_flash"}
    # WAV의 준비 소리를 실제 타격보다 먼저 시작해 주 타격음을 맞춘다.
    attack_leads = {
        "slayer": (.10, .05, .25), "warrior": (.02, .22, .22),
        "archer": (.10, .10, .12), "mage": (0, .34, .62),
        "assassin": (.03, .04, .28), "cardmaster": (.08, 0, 0),
    }
    common_cues = ("ui_click", "move", "hit", "heal", "death", "hero_awaken", "stun", "dice_roll")

    def __init__(self, directory):
        self.directory = directory
        self.clips = {}
        self._played_at = {}
        self._battle = self._cast = self._attack = self._pending = None
        self._seen_pending = None
        self._pending_caster_id = self._suit = None
        self._card_effect_attack = None
        self._box_step = None
        self._box_phases = set()
        self._hp = self._positions = self._heroes = self._stunned = {}
        self._dead = set()

    def _load_portion(self, name, start, end):
        """필요한 WAV 구간만 메모리에 만들고 양 끝을 짧게 페이드한다."""
        with wave.open(str(self.directory / f"{name}.wav"), "rb") as source:
            rate, channels = source.getframerate(), source.getnchannels()
            first = min(source.getnframes(), round(start * rate))
            last = source.getnframes() if end is None else min(source.getnframes(), round(end * rate))
            source.setpos(first)
            data = array("h", source.readframes(max(0, last - first)))
        if sys.byteorder != "little":
            data.byteswap()
        frames = len(data) // channels
        fade = min(round(rate * .008), frames // 2)
        for i in range(fade):
            gain = i / max(1, fade)
            for channel in range(channels):
                for frame in (i, frames - 1 - i):
                    index = frame * channels + channel
                    data[index] = round(data[index] * gain)
        if sys.byteorder != "little":
            data.byteswap()
        output = BytesIO()
        with wave.open(output, "wb") as target:
            target.setnchannels(channels)
            target.setsampwidth(2)
            target.setframerate(rate)
            target.writeframes(data.tobytes())
        buffer = create_string_buffer(output.getvalue())
        stream = pico2d.SDL_RWFromConstMem(buffer, len(output.getvalue()))
        chunk = pico2d.Mix_LoadWAV_RW(stream, 1)
        if not chunk:
            raise OSError(f"효과음 구간을 읽을 수 없습니다: {name}")
        return pico2d.Wav(chunk)

    def play(self, name, *, start=0.0, end=None):
        if not getattr(pico2d, "audio_on", False):
            return
        key = name if start == 0 and end is None else (name, start, end)
        now = monotonic()
        if now - self._played_at.get(key, -1) < .05:
            return
        if key not in self.clips:
            clip = (pico2d.load_wav(str(self.directory / f"{name}.wav")) if key == name
                    else self._load_portion(name, start, end))
            volume = 38 if name in ("ui_click", "move", "dice_roll") else 42 if name in ("hit", "stun") else 56
            clip.set_volume(volume)
            self.clips[key] = clip
        self.clips[key].play()
        self._played_at[key] = now

    def _play_attack(self, caster, pending, *, end=None):
        if pending is not None and self._attack is pending:
            return
        slot = pending.slot if pending is not None else 0
        if caster.character_id == "cardmaster" and slot == 2:
            # 상자는 설치 모션 뒤 별도 단계로 재생한다.
            self._attack = pending
            return
        cues = self.skill_sounds.get(caster.character_id)
        if cues is not None:
            if end is not None:
                self.play(cues[slot], end=end)
            else:
                self.play(cues[slot])
        self._attack = pending

    def update_attack(self, battle, elapsed, impact_time, duration):
        pending = battle.pending_skill
        if pending is None:
            return
        caster = battle.current
        lead = self.attack_leads.get(caster.character_id, (0, 0, 0))[pending.slot]
        start = max(0, impact_time - lead)
        if elapsed + 1e-8 >= start:
            end = duration - start if pending.slot == 2 and caster.character_id in ("archer", "mage") else None
            self._play_attack(caster, pending, end=end)

    def update_box(self, battle, elapsed):
        step = battle.pending_box_step
        if step is not self._box_step:
            self._box_step = step
            self._box_phases.clear()
        if step is None:
            return
        cue = "cardmaster/hero_magic_box"
        delay = .3 if step.spawn else 0
        phases = (("drop", 0, 0, .28),) if step.spawn else ()
        phases += (("burst", delay, .28, .78),)
        if step.destination is not None:
            phases += (("blink", delay + .3, .83, 1.42),)
        for phase, at, start, end in phases:
            if elapsed + 1e-8 >= at and phase not in self._box_phases:
                self.play(cue, start=start, end=end)
                self._box_phases.add(phase)

    def sync(self, battle):
        fresh = battle is not self._battle
        pieces = {piece.identifier: piece for piece in battle.board.pieces}
        hp = {key: piece.current_hp for key, piece in pieces.items()}
        heroes = {key: piece.hero for key, piece in pieces.items()}
        stunned = {key: piece.stunned for key, piece in pieces.items()}
        if fresh:
            self._battle = battle
            self._cast = self._attack = self._pending = self._seen_pending = None
            self._card_effect_attack = self._box_step = None
            self._pending_caster_id = self._suit = None
            self._box_phases.clear()
            self._hp, self._heroes, self._stunned = hp, heroes, stunned
            self._positions = {key: piece.position for key, piece in pieces.items()}
            self._dead = set()
        cast, pending = battle.last_cast, battle.pending_skill
        if pending is not self._seen_pending:
            if pending is not None:
                self._pending = pending
                self._pending_caster_id = battle.current.identifier
                self._suit = battle.card_draw.suit.slug if battle.card_draw is not None else None
                if battle.current.character_id == "cardmaster" and pending.slot == 1:
                    self._play_attack(battle.current, pending)
            self._seen_pending = pending
        new_cast = cast is not None and cast is not self._cast
        hit_death = passive_heal = card_heal = False
        stun_hit = False
        if new_cast:
            caster = pieces.get(cast.caster_id)
            attack = pending if pending is not None else self._pending
            if caster is not None and caster.identifier != self._pending_caster_id:
                attack = None
            if caster is not None and battle.pending_box_step is None:
                self._play_attack(caster, attack)
                if (caster.character_id == "cardmaster" and attack is not None and attack.slot == 0
                        and self._card_effect_attack is not attack and self._suit is not None):
                    suit = self._suit
                    self.play(f"cardmaster/{self.card_sounds[suit]}")
                    self._card_effect_attack = attack
                    card_heal = suit == "heart"
            if any(hit.damage > 0 or hit.mark_executed for hit in cast.hits):
                self.play("hit")
            stun_hit = any(hit.stun_applied for hit in cast.hits)
            hit_death = any(pieces[hit.piece_id].current_hp <= 0 and hit.piece_id not in self._dead for hit in cast.hits)
            passive_heal = any(hit.passive_triggered and pieces[hit.piece_id].current_hp > 0
                               and pieces[hit.piece_id].character_id in ("slayer", "cardmaster") for hit in cast.hits)
        awakened = {key for key in heroes if heroes[key] and not self._heroes.get(key, heroes[key])}
        if awakened:
            self.play("hero_awaken")
        if not card_heal and (passive_heal or any(value > self._hp.get(key, value) and key not in awakened
                                                for key, value in hp.items())):
            self.play("heal")
        if stun_hit or any(value and not self._stunned.get(key, value) for key, value in stunned.items()):
            self.play("stun")
        if hit_death or any(value <= 0 < self._hp.get(key, value) for key, value in hp.items()):
            self.play("death")
        positions = {key: piece.position for key, piece in pieces.items()}
        if not fresh and positions != self._positions and not new_cast:
            self.play("move")
        self._dead = {key for key, value in hp.items() if value <= 0}
        self._hp, self._positions, self._heroes, self._stunned, self._cast = hp, positions, heroes, stunned, cast

    def close(self):
        self.clips.clear()
