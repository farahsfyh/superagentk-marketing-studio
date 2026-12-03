"""Offline speech adapters with identical 24 kHz mono PCM output."""
from array import array
import math
import os
from pathlib import Path
import subprocess
import wave

from editor.plan import PlanError, require

RATE = 24000


class Mock:
    def speak(self, text, language, destination):
        """Produce a short timing cue so Mock never needs an installed voice."""
        count = int(RATE * min(.55, .15 + len(text) * .004))
        samples = array('h', (int(3500 * math.sin(math.tau * 330 * i / RATE)
                                  * math.sin(math.pi * i / count)) for i in range(count)))
        with wave.open(str(destination), 'wb') as output:
            output.setparams((1, 2, RATE, 0, 'NONE', ''))
            output.writeframes(samples.tobytes())


SCRIPT = r"""
param([string]$Source, [string]$Destination, [string]$Language)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    $voice = $synth.GetInstalledVoices() | Where-Object {
        $_.Enabled -and $_.VoiceInfo.Culture.TwoLetterISOLanguageName -eq $Language
    } | Select-Object -First 1
    if (-not $voice) { exit 3 }
    $synth.SelectVoice($voice.VoiceInfo.Name)
    $format = [System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(
        24000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
        [System.Speech.AudioFormat.AudioChannel]::Mono)
    $synth.SetOutputToWaveFile($Destination, $format)
    $synth.Speak([IO.File]::ReadAllText($Source, [Text.Encoding]::UTF8))
} finally {
    $synth.Dispose()
}
"""


class WindowsSpeech:
    """Use a matching installed Windows System.Speech voice."""
    def speak(self, text, language, destination):
        require(os.name == 'nt', 'Windows Speech requires Windows.')
        root = Path(destination).parent
        script = root / 'speak.ps1'
        source = root / 'script.txt'
        script.write_text(SCRIPT, encoding='utf-8')
        source.write_text(text, encoding='utf-8')
        try:
            result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive',
                                     '-File', str(script), str(source), str(destination), language],
                                    capture_output=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired):
            raise PlanError('Windows Speech could not start or timed out.') from None
        require(result.returncode != 3, 'Install a Windows Speech voice for this story language.')
        require(result.returncode == 0, 'Windows Speech could not synthesize the story.')


def adapter():
    name = os.getenv('AUTOPILOT_TTS_PROVIDER', 'mock').strip().lower()
    require(name in ('mock', 'windows'), 'Choose mock or windows for the narration provider.')
    return Mock() if name == 'mock' else WindowsSpeech()
