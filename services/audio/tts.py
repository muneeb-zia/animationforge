"""Local text-to-speech with automatic engine selection.

Order: Piper (if configured) -> Windows SAPI -> macOS ``say`` -> espeak-ng.
Every engine is free and offline.  Output is normalised to 44.1 kHz mono WAV.
"""

from __future__ import annotations

import platform
import shutil
import subprocess
import tempfile
from pathlib import Path

from core.config import get_settings
from core.errors import ProviderInvocationError
from services.render.ffmpeg import run_ffmpeg

_PS_SCRIPT = r"""
param([string]$TextFile, [string]$Out, [string]$Gender, [int]$Rate)
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$g = [System.Speech.Synthesis.VoiceGender]::NotSet
if ($Gender -eq 'male') { $g = [System.Speech.Synthesis.VoiceGender]::Male }
if ($Gender -eq 'female') { $g = [System.Speech.Synthesis.VoiceGender]::Female }
try { $s.SelectVoiceByHints($g) } catch {}
$s.Rate = $Rate
$s.SetOutputToWaveFile($Out)
$s.Speak([System.IO.File]::ReadAllText($TextFile, [System.Text.Encoding]::UTF8))
$s.Dispose()
"""


def available_engine() -> str | None:
    s = get_settings()
    if s.piper_binary and Path(s.piper_binary).exists() and (s.piper_model_male or s.piper_model_female):
        return "piper"
    system = platform.system()
    if system == "Windows" and shutil.which("powershell"):
        return "sapi"
    if system == "Darwin" and shutil.which("say"):
        return "say"
    if shutil.which("espeak-ng") or shutil.which("espeak"):
        return "espeak"
    return None


def synthesize(text: str, out_wav: Path, voice: str = "neutral", rate: int = 0) -> str:
    """Synthesize *text* into *out_wav* (44.1 kHz mono).  Returns the engine used."""
    engine = available_engine()
    if engine is None:
        raise ProviderInvocationError("No local TTS engine available (install Piper or espeak-ng)")
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        tmpd = Path(tmp)
        raw = tmpd / "raw.wav"
        txt = tmpd / "text.txt"
        txt.write_text(text, encoding="utf-8")
        s = get_settings()
        if engine == "piper":
            model = (s.piper_model_female if voice == "female" else s.piper_model_male) or (
                s.piper_model_male or s.piper_model_female
            )
            cmd = [s.piper_binary, "--model", model, "--output_file", str(raw)]
            _run(cmd, input_bytes=text.encode("utf-8"))
        elif engine == "sapi":
            ps1 = tmpd / "tts.ps1"
            ps1.write_text(_PS_SCRIPT, encoding="utf-8")
            _run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                  "-File", str(ps1), "-TextFile", str(txt), "-Out", str(raw),
                  "-Gender", voice, "-Rate", str(rate)])
        elif engine == "say":
            raw = tmpd / "raw.aiff"
            _run(["say", "-o", str(raw), "-f", str(txt)])
        else:
            exe = shutil.which("espeak-ng") or shutil.which("espeak") or "espeak-ng"
            _run([exe, "-w", str(raw), "-f", str(txt)])
        if not raw.exists() or raw.stat().st_size < 100:
            raise ProviderInvocationError(f"TTS engine '{engine}' produced no audio")
        trim = (
            "silenceremove=start_periods=1:start_threshold=-45dB,areverse,"
            "silenceremove=start_periods=1:start_threshold=-45dB,areverse"
        )
        run_ffmpeg(["-i", str(raw), "-af", trim, "-ar", "44100", "-ac", "1",
                    "-sample_fmt", "s16", str(out_wav)])
    return engine


def _run(cmd: list[str], input_bytes: bytes | None = None) -> None:
    proc = subprocess.run(cmd, input=input_bytes, capture_output=True, timeout=120)  # noqa: S603
    if proc.returncode != 0:
        raise ProviderInvocationError(
            f"TTS command failed: {proc.stderr.decode('utf-8', 'replace')[-300:]}"
        )
