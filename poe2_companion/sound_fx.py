"""
Generador y reproductor ligero de sonidos de ejemplo (100% stdlib: wave + struct + winsound).
Permite escuchar al instante el volumen real al mover los deslizadores de sonido de la App
y del Creador de Filtros (.filter de PoE 2).
"""
from __future__ import annotations

import io
import math
import struct
import wave

try:
    import winsound as _winsound  # type: ignore[import-not-found]
except Exception:  # pragma: no cover - no Windows
    _winsound = None

# Mantiene viva la referencia al último buffer WAV mientras SND_ASYNC lo reproduce.
_LAST_WAV_BUF: bytes = b""

_SAMPLE_RATE = 22050

# Frecuencias base distintas para diferenciar IDs de sonido de filtro de PoE 2 (1..16).
_FILTER_SOUND_FREQS: dict[int, tuple[float, ...]] = {
    1: (587.33, 880.0),          # D5 -> A5 (clásico Drop Alto)
    2: (523.25,),                # C5 (campanilla limpia)
    3: (659.25,),                # E5 (brillante)
    4: (440.0,),                 # A4 (suave)
    5: (493.88, 739.99),         # B4 -> F#5
    6: (523.25, 659.25, 1046.5), # Acorde Tier S (C5 - E5 - C6)
    7: (392.0, 587.33),          # G4 -> D5
    8: (698.46,),                # F5
    9: (783.99,),                # G5
    10: (349.23, 523.25),        # F4 -> C5
    11: (880.0,),                # A5
    12: (987.77,),               # B5
    13: (440.0, 659.25),         # A4 -> E5
    14: (554.37, 830.61),        # C#5 -> G#5
    15: (622.25,),               # D#5
    16: (587.33, 880.0, 1174.66),# Acorde D5 - A5 - D6
}


def generate_chime_wav(volume: float, sound_id: int = 1, kind: str = "filter") -> bytes:
    """Genera un WAV PCM 16-bit mono en memoria escalado perceptualmente por `volume` (0.0..1.0)."""
    vol = max(0.0, min(1.0, float(volume)))
    if vol <= 0.0:
        return b""

    # Escalado perceptual para que los pasos bajos/medios/altos se distingan con claridad.
    amp = (vol ** 1.35) * 0.72

    if kind == "whisper":
        notes: tuple[tuple[float, float, float], ...] = (
            (587.33, 0.0, 0.11),
            (880.0, 0.095, 0.15),
        )
        total_dur = 0.255
    elif kind == "equip":
        notes = (
            (783.99, 0.0, 0.085),
            (1046.5, 0.06, 0.11),
        )
        total_dur = 0.18
    else:
        sid = max(1, min(16, int(sound_id or 1)))
        freqs = _FILTER_SOUND_FREQS.get(sid, (587.33,))
        if len(freqs) == 1:
            notes = ((freqs[0], 0.0, 0.21),)
            total_dur = 0.22
        elif len(freqs) == 2:
            notes = (
                (freqs[0], 0.0, 0.11),
                (freqs[1], 0.075, 0.15),
            )
            total_dur = 0.235
        else:
            notes = (
                (freqs[0], 0.0, 0.14),
                (freqs[1], 0.055, 0.15),
                (freqs[2], 0.11, 0.16),
            )
            total_dur = 0.28

    total_samples = int(_SAMPLE_RATE * total_dur)
    samples = [0.0] * total_samples
    two_pi = 2.0 * math.pi

    for freq, start_s, dur_s in notes:
        s_idx = max(0, int(start_s * _SAMPLE_RATE))
        n_len = max(1, int(dur_s * _SAMPLE_RATE))
        e_idx = min(total_samples, s_idx + n_len)
        attack_n = max(1, int(0.008 * _SAMPLE_RATE))
        for i in range(s_idx, e_idx):
            local = i - s_idx
            t = local / _SAMPLE_RATE
            if local < attack_n:
                env = local / attack_n
            else:
                decay_t = (local - attack_n) / max(1, (n_len - attack_n))
                env = math.exp(-4.2 * decay_t)
            # Fundamental + sobretono suave (2x) + matiz 3x leve para timbre tipo campanilla
            wave_v = (
                0.76 * math.sin(two_pi * freq * t)
                + 0.18 * math.sin(two_pi * freq * 2.0 * t)
                + 0.06 * math.sin(two_pi * freq * 3.0 * t)
            )
            samples[i] += wave_v * env * amp

    pcm_frames = bytearray()
    for val in samples:
        clamped = max(-0.98, min(0.98, val))
        pcm_frames += struct.pack("<h", int(clamped * 32767.0))

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(_SAMPLE_RATE)
        wf.writeframes(bytes(pcm_frames))
    return buf.getvalue()


def play_sample_sound(volume: float, sound_id: int = 1, kind: str = "filter") -> bool:
    """Reproduce un sonido de ejemplo asíncrono en Windows al volumen indicado (0.0..1.0)."""
    global _LAST_WAV_BUF
    if _winsound is None:
        return False
    wav = generate_chime_wav(volume, sound_id=sound_id, kind=kind)
    if not wav:
        return False
    try:
        _LAST_WAV_BUF = wav
        _winsound.PlaySound(_LAST_WAV_BUF, _winsound.SND_MEMORY | _winsound.SND_ASYNC)
        return True
    except Exception:
        return False
