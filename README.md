# Room Corrector

Windows speaker calibration using the Wireless Audio GUI's React, TanStack Router, shadcn, webpack, pywebview, and system-tray layout. The Python bridge uses sounddevice with shared-mode WASAPI.

## Run

Install [uv](https://docs.astral.sh/uv/) and Node.js if needed. The GUI uses the Microsoft Edge WebView2 runtime.

```powershell
uv sync --locked
npm ci
npm run build
uv run --locked python -m src_python
```

For frontend development, run `npm run dev` and then `uv run --locked python -m src_python --dev` in a second terminal. Closing the window cancels measurement and hides the app. Use **Quit** in the tray to exit.

After `npm ci`, run `uv run --locked --group build python build.py` to package a standalone executable in `dist_pyinstaller`. Add `--onedir` for a directory bundle.

## Calibrate

1. Select your Windows output and microphone. With a multi-input interface, pick the input your microphone is plugged into. To expose rear channels on a surround system listed as stereo, configure its speaker layout in Windows and restart the app.
2. Place the microphone at ear height at your listening position. Pause other audio and start with low playback volume. Choose a rear speaker under **Identify speaker** and click **Play tone** to check routing. If several speakers play, check Windows spatial audio and any receiver or driver upmixing.
3. Select the speakers and click **Generate EQ profile**. The app plays a logarithmic sine sweep on each channel and records the response. It cuts broad peaks and trims louder main speakers. It saves a profile after every selected speaker passes, with a separate correction band for LFE.
4. For Windows playback, install [Equalizer APO](https://sourceforge.net/projects/equalizerapo/) and enable it on your output using its Device Selector. Reopen Room Corrector and click **Apply saved profile**, or check **Apply after generating the EQ profile** before measuring. If Windows denies config-folder writes, launch the production app from an administrator PowerShell.

**Bypass** disables the linked profile and keeps the saved calibration. Use it before measuring again. The app adds its own include to Equalizer APO's config and saves a copy of the original config before linking. **Open profile folder** opens the generated Equalizer APO file. This file targets the measured endpoint and channel count, and works through Windows shared-mode playback when Equalizer APO is enabled on that output.

The result reflects one listening position and the microphone's response. Correction covers broad EQ and level trim. It has no time alignment, and individual speakers require individually addressable Windows channels.

## Measure relative speaker distances

Put the microphone at the listening position, select at least two speakers, enter the room temperature, and click **Measure for Realtek** (or **Measure speakers** on other outputs). By default, the app plays a rising sine sweep through each chosen speaker in turn, repeating the sequence to confirm the arrival times. Choose **Simultaneous multi-tone** to play one composite tone across the selected speakers instead. Each speaker gets its own FFT frequency bins in that mode. The app waits at least 0.5 seconds to sample room noise and gives a changing baseline up to two seconds.

The capture graph shows what the microphone picked up, including on failed runs. The app uses the quiet interval and the unused FFT bins to estimate and subtract noise power from magnitude and level measurements. Select a speaker to inspect a matched waveform, relative magnitude, and residual phase. A stable inverted match can flag apparent polarity. The phase plot uses each speaker's assigned frequencies, so there is no direct speaker-to-speaker phase comparison at identical frequencies.

The earliest confirmed main-speaker arrival is the zero for relative delay and distance. The rising-sweep test searches a wide timing window to account for playback latency, then compares sweeps around the shared arrival offset. The app calculates sound speed from temperature and suggests adding delay to match the latest confirmed main speaker. A weak or unconfirmed sweep can produce a marked approximate distance when there is a detectable match. It does not set the timing reference or receive a delay-to-add recommendation. The LFE test focuses on 42–120 Hz and does not enter the distance or delay calculations. If the microphone cannot capture it, the main speakers can still report results.

Level trims use the quietest measured main speaker as a target. They are withheld when the recording level changes by 3 dB or more during the steady test tone. The frequency plot omits bins too close to the noise floor. Room reflections and audio processing can still affect apparent timing. Absolute distance requires calibrating hardware latency.

This panel reports suggestions. The separate **Generate EQ profile** workflow measures per-speaker EQ for the Equalizer APO profile.

### Transfer settings to Realtek Audio Console

With the Realtek output selected, confirmed results show a **Realtek Room Correction values** table. Measure with Realtek Room Correction disabled, enter the suggested gains in the console, then enable correction and compare at your listening position. If you want distance entries, use the nearest speaker's existing console distance as the starting value, in feet or meters. The app adds each measured relative offset to that value. The starting value is a shared offset, not a new physical distance measurement. The table is meant for manual entry, and console controls may require rounding.

The speaker waveform starts without artificial alignment. **Shift recording to the detected peak** shows what the match looks like after alignment. The correlation graph shows candidate offsets for the selected excerpt. These offsets include device timing and are separate from the speaker-to-speaker delay values.
