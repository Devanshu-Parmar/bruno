#!/usr/bin/env python3
"""
BRUNO — Microphone Test Script
Verifies that audio input is working correctly.
"""

import sys
import time
import numpy as np

def main():
    print("\n╔══════════════════════════════════════════╗")
    print("║     🎤 BRUNO — Microphone Test           ║")
    print("╚══════════════════════════════════════════╝\n")

    # ─── CHECK SOUNDDEVICE ───
    try:
        import sounddevice as sd
        print("✓ sounddevice imported successfully")
    except ImportError:
        print("✗ sounddevice not installed!")
        print("  Run: pip install sounddevice")
        sys.exit(1)

    # ─── LIST AUDIO DEVICES ───
    print("\n─── Available Audio Devices ───\n")
    devices = sd.query_devices()
    
    input_devices = []
    for i, device in enumerate(devices):
        if device['max_input_channels'] > 0:
            marker = " ← DEFAULT" if i == sd.default.device[0] else ""
            print(f"  [{i}] {device['name']} "
                  f"(in: {device['max_input_channels']} ch, "
                  f"{int(device['default_samplerate'])} Hz){marker}")
            input_devices.append(i)

    if not input_devices:
        print("\n✗ No input devices found!")
        print("  Make sure a microphone is connected.")
        sys.exit(1)

    default_input = sd.default.device[0]
    print(f"\n  Using device [{default_input}]: {devices[default_input]['name']}")

    # ─── TEST RECORDING ───
    print("\n─── Recording Test (3 seconds) ───\n")
    print("  🎤 Speak now...")

    sample_rate = 16000
    duration = 3

    try:
        recording = sd.rec(
            int(duration * sample_rate),
            samplerate=sample_rate,
            channels=1,
            dtype='float32'
        )
        
        # Show live levels
        for i in range(duration * 10):
            time.sleep(0.1)
            # Calculate current level from what's recorded so far
            samples_so_far = int((i + 1) * sample_rate / 10)
            if samples_so_far < len(recording):
                chunk = recording[:samples_so_far]
                level = np.abs(chunk).mean()
                bars = int(level * 500)
                bar_str = "█" * min(bars, 50)
                print(f"\r  Level: [{bar_str:<50}] {level:.4f}", end="", flush=True)
        
        sd.wait()
        print("\n")

    except Exception as e:
        print(f"\n✗ Recording failed: {e}")
        print("  Check your microphone permissions and connections.")
        sys.exit(1)

    # ─── ANALYZE RECORDING ───
    audio_data = recording.flatten()
    
    peak = np.max(np.abs(audio_data))
    mean_level = np.mean(np.abs(audio_data))
    rms = np.sqrt(np.mean(audio_data ** 2))
    
    print("─── Recording Analysis ───\n")
    print(f"  Duration:    {duration}s")
    print(f"  Sample Rate: {sample_rate} Hz")
    print(f"  Samples:     {len(audio_data)}")
    print(f"  Peak Level:  {peak:.4f}")
    print(f"  Mean Level:  {mean_level:.4f}")
    print(f"  RMS Level:   {rms:.4f}")

    # ─── VERDICT ───
    print("\n─── Verdict ───\n")
    
    if peak < 0.001:
        print("  ✗ NO AUDIO DETECTED!")
        print("    - Check if microphone is muted")
        print("    - Check system audio input settings")
        print("    - Try a different microphone")
        sys.exit(1)
    elif peak < 0.01:
        print("  ⚠ Very low audio level detected")
        print("    - Increase microphone volume")
        print("    - Move closer to the microphone")
    elif peak > 0.95:
        print("  ⚠ Audio is clipping (too loud)")
        print("    - Reduce microphone volume")
    else:
        print("  ✓ Microphone is working great!")
        print(f"    Audio level is good (peak: {peak:.3f})")

    # ─── SAVE TEST RECORDING ───
    try:
        import soundfile as sf
        test_file = "tmp/mic_test.wav"
        sf.write(test_file, audio_data, sample_rate)
        print(f"\n  Test recording saved: {test_file}")
    except Exception:
        pass

    print("\n✅ Microphone test complete!\n")


if __name__ == "__main__":
    main()