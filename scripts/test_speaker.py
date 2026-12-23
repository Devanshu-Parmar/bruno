#!/usr/bin/env python3
"""
BRUNO — Speaker/Audio Output Test Script
Verifies that audio output is working correctly.
"""

import sys
import time
import numpy as np

def main():
    print("\n╔══════════════════════════════════════════╗")
    print("║     🔊 BRUNO — Speaker Test              ║")
    print("╚══════════════════════════════════════════╝\n")

    # ─── CHECK SOUNDDEVICE ───
    try:
        import sounddevice as sd
        print("✓ sounddevice imported successfully")
    except ImportError:
        print("✗ sounddevice not installed!")
        print("  Run: pip install sounddevice")
        sys.exit(1)

    # ─── LIST OUTPUT DEVICES ───
    print("\n─── Available Output Devices ───\n")
    devices = sd.query_devices()
    
    output_devices = []
    for i, device in enumerate(devices):
        if device['max_output_channels'] > 0:
            marker = " ← DEFAULT" if i == sd.default.device[1] else ""
            print(f"  [{i}] {device['name']} "
                  f"(out: {device['max_output_channels']} ch, "
                  f"{int(device['default_samplerate'])} Hz){marker}")
            output_devices.append(i)

    if not output_devices:
        print("\n✗ No output devices found!")
        sys.exit(1)

    default_output = sd.default.device[1]
    print(f"\n  Using device [{default_output}]: {devices[default_output]['name']}")

    # ─── GENERATE TEST TONE ───
    print("\n─── Playing Test Tone ───\n")
    
    sample_rate = 44100
    duration = 2.0

    # Generate a pleasant two-tone sequence
    t = np.linspace(0, duration, int(sample_rate * duration), endpoint=False)
    
    # First tone (440 Hz - A4) for 1 second, then (523 Hz - C5) for 1 second
    half = len(t) // 2
    tone = np.zeros_like(t)
    tone[:half] = 0.3 * np.sin(2 * np.pi * 440 * t[:half])
    tone[half:] = 0.3 * np.sin(2 * np.pi * 523 * t[half:])
    
    # Fade in/out to avoid clicks
    fade_len = int(0.05 * sample_rate)
    fade_in = np.linspace(0, 1, fade_len)
    fade_out = np.linspace(1, 0, fade_len)
    tone[:fade_len] *= fade_in
    tone[-fade_len:] *= fade_out

    print("  🔊 You should hear two tones (A4 → C5)...")
    print("     Playing now...", end="", flush=True)

    try:
        sd.play(tone.astype(np.float32), sample_rate)
        sd.wait()
        print(" Done!")
    except Exception as e:
        print(f"\n\n  ✗ Playback failed: {e}")
        print("    Check your speaker/headphone connection")
        print("    Check system audio output settings")
        sys.exit(1)

    # ─── ASK USER ───
    print("\n─── Verification ───\n")
    response = input("  Did you hear the tones? [Y/n]: ").strip().lower()

    if response in ('', 'y', 'yes'):
        print("\n  ✓ Speaker is working correctly!")
    else:
        print("\n  ✗ Speaker test failed")
        print("    Troubleshooting:")
        print("    - Check volume is not muted")
        print("    - Check correct output device is selected")
        print("    - Try: speaker-test -t sine -f 440 -l 1 (Linux)")
        sys.exit(1)

    # ─── TEST TTS IF AVAILABLE ───
    print("\n─── TTS Test (optional) ───\n")
    
    try:
        # Try espeak first (lightest)
        import subprocess
        result = subprocess.run(
            ['espeak-ng', '--version'],
            capture_output=True, text=True
        )
        if result.returncode == 0:
            print("  Testing espeak-ng TTS...")
            subprocess.run(
                ['espeak-ng', '-v', 'en', 'Hello! I am Bruno, your personal assistant.'],
                timeout=10
            )
            print("  ✓ espeak-ng TTS working!")
    except FileNotFoundError:
        try:
            import subprocess
            subprocess.run(
                ['espeak', 'Hello! I am Bruno, your personal assistant.'],
                timeout=10
            )
            print("  ✓ espeak TTS working!")
        except FileNotFoundError:
            print("  ⚠ espeak not found. Will use Piper TTS instead.")
    except Exception as e:
        print(f"  ⚠ TTS test skipped: {e}")

    print("\n✅ Speaker test complete!\n")


if __name__ == "__main__":
    main()