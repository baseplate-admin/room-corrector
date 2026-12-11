from threading import Event, Lock, Thread
import time

from .audio import apo, devices, measurement


class Api:
    def __init__(self):
        self._lock = Lock()
        self._cancel = Event()
        self._state = dict(
            running=False,
            message="",
            completed=0,
            total=0,
            results=[],
            distance_output=None,
            ranges={},
            capture_graph=None,
            range_message="",
            kind="",
            calibration_output=None,
        )

    def setup(self):
        return dict(devices.devices(), apo=apo.status())

    def status(self):
        with self._lock:
            return dict(self._state)

    def _update(self, **values):
        with self._lock:
            if self._state["kind"] == "range" and "message" in values:
                values["range_message"] = values["message"]
            self._state.update(values)

    def stop(self):
        with self._lock:
            if self._state["running"]:
                self._cancel.set()

    def test(self, output_id, channel, level):
        return self._start(False, output_id, None, 0, [channel], level)

    def calibrate(
        self, output_id, mic_id, mic_channel, channels, level, auto_apply=False
    ):
        return self._start(
            True, output_id, mic_id, mic_channel, channels, level, auto_apply
        )

    def range_speakers(self, output_id, mic_id, mic_channel, channels, level, temperature, method="rising"):
        if not -20 <= temperature <= 50:
            raise ValueError("Enter a room temperature between -20 and 50 degrees Celsius.")
        if len(set(channels)) < 2:
            raise ValueError("Select at least two speakers to compare arrival times.")
        if method not in ("rising", "simultaneous"):
            raise ValueError("Choose a supported speaker test signal.")
        return self._start(True, output_id, mic_id, mic_channel, channels, level, ranging=(temperature, method))

    def _start(
        self,
        calibrate,
        output_id,
        mic_id,
        mic_channel,
        channels,
        level,
        auto_apply=False,
        ranging=None,
    ):
        with self._lock:
            if self._state["running"]:
                raise RuntimeError("An audio task is already running.")
            if not -45 <= level <= -20:
                raise ValueError("Select a sweep level between -45 and -20 dBFS.")
            inventory = devices.devices()
            output = next(
                (item for item in inventory["outputs"] if item["id"] == output_id), None
            )
            mic = next(
                (item for item in inventory["microphones"] if item["id"] == mic_id),
                None,
            )
            if output is None:
                raise ValueError("Choose a Windows output device.")
            if not channels or any(
                type(i) is not int or not 0 <= i < output["count"] for i in channels
            ):
                raise ValueError("Choose one or more speaker channels.")
            if calibrate:
                if mic is None or not 0 <= mic_channel < mic["count"]:
                    raise ValueError("Choose a microphone and input channel.")
                if apo.status()["configured"]:
                    raise RuntimeError(
                        "Bypass the existing Room Corrector profile before measuring."
                    )
            channels = list(dict.fromkeys(channels))
            self._cancel.clear()
            changes = dict(
                running=True,
                message="Opening audio devices",
                completed=0,
                total=len(channels),
                kind="range" if ranging else "calibration" if calibrate else "test",
            )
            if ranging:
                changes.update(distance_output=output["guid"], ranges={}, capture_graph=None,
                               range_message="Opening audio devices")
            elif calibrate:
                changes.update(results=[], calibration_output=output["guid"])
            self._state.update(changes)
            if ranging:
                target = self._range
                arguments = (output, mic, mic_channel, channels, level, *ranging)
            else:
                target = self._run
                arguments = (
                    calibrate,
                    output,
                    mic,
                    mic_channel,
                    channels,
                    level,
                    auto_apply,
                )
            Thread(
                target=target, args=arguments, name="calibration", daemon=True
            ).start()
        return True

    def _range(self, output, mic, mic_channel, channels, level, temperature, method):
        try:
            if method == "rising":
                self._update(message="Recording rising sweeps, one speaker at a time.")
                playback, slots = devices.rising_sweep_signal(output, mic, channels, level)
            else:
                self._update(message="Recording the simultaneous speaker tone.")
                playback, sources, tone_start = devices.ranging_signal(output, mic, channels, level)
            recording, start, baseline, error = devices.capture_layout(
                output, mic, mic_channel, playback, self._cancel
            )
            if self._cancel.is_set():
                raise InterruptedError
            graph = measurement.capture_graph(
                playback, output["rate"], recording, mic["rate"], start, baseline
            )
            graph["level_change_db"] = None if method == "rising" else measurement.input_level_change(
                recording, mic["rate"], start + tone_start)
            self._update(capture_graph=graph)
            if method == "rising":
                readings = measurement.compare_rising_sweeps(
                    slots, output, recording, mic["rate"], start, temperature, error, baseline
                )
            else:
                readings = measurement.compare_layout(
                    sources, output, recording, mic["rate"], start, tone_start, temperature, error, baseline
                )
            if self._cancel.is_set():
                raise InterruptedError
            count = sum(reading["meters"] is not None for reading in readings.values())
            estimates = sum(reading["meters"] is not None and reading["low_confidence"]
                            for reading in readings.values())
            if error:
                message = error
            elif count < 2:
                message = "Fewer than two speakers gave usable arrivals. Check the recording below."
            else:
                message = f"Relative timing available for {count} speakers ({estimates} approximate)."
            self._update(ranges=readings, completed=len(channels), message=message)
        except InterruptedError:
            self._update(message="Audio stopped.")
        except Exception as error:
            self._update(message=str(error))
        finally:
            self._update(running=False)

    def _run(self, calibrate, output, mic, mic_channel, channels, level, auto_apply):
        try:
            results = {}
            failures = []
            for sequence, index in enumerate(channels, 1):
                if self._cancel.is_set():
                    raise InterruptedError
                channel = output["channels"][index]
                name, lfe = channel["name"], channel["lfe"]
                self._update(
                    message=f"{'Measuring' if calibrate else 'Testing'} {name}"
                )
                if not calibrate:
                    hz = 63 if lfe else 500
                    samples = devices.tone(output["rate"], hz, hz, 0.65, level)
                    devices.play(output, index, samples, self._cancel)
                else:
                    low, high = (24, 125) if lfe else (40, min(6500, mic["rate"] * 0.4))
                    samples = devices.tone(output["rate"], low, high, 2.6, level)
                    recording = devices.capture_sweep(
                        output, mic, mic_channel, index, samples, self._cancel
                    )
                    try:
                        results[index] = measurement.measure(
                            samples, output["rate"], recording, mic["rate"], lfe
                        )
                    except ValueError as error:
                        failures.append(f"{name}: {error}")
                self._update(completed=sequence)
            if self._cancel.is_set():
                raise InterruptedError
            if failures:
                raise RuntimeError(" ".join(failures))
            if calibrate:
                measurement.match_levels(results, output["channels"])
                apo.DATA.mkdir(parents=True, exist_ok=True)
                apo.atomic_write(apo.SAVED, apo.profile(output, results))
                rows = [
                    dict(name=output["channels"][index]["name"], **entry)
                    for index, entry in results.items()
                ]
                self._update(results=rows)
                if auto_apply:
                    try:
                        apo.apply()
                    except (RuntimeError, OSError) as error:
                        raise RuntimeError(f"Calibration saved. {error}") from error
                    self._update(
                        message="Calibration saved and linked in Equalizer APO."
                    )
                else:
                    self._update(
                        message="Calibration saved. Apply it to Windows when ready."
                    )
            else:
                self._update(message="Test tone finished.")
        except InterruptedError:
            self._update(message="Audio stopped.")
        except Exception as error:
            self._update(message=str(error))
        finally:
            self._update(running=False)

    def apply_profile(self):
        with self._lock:
            if self._state["running"]:
                raise RuntimeError("Wait for the audio task to finish.")
            apo.apply()
            return apo.status()

    def bypass_profile(self):
        with self._lock:
            if self._state["running"]:
                raise RuntimeError("Wait for the audio task to finish.")
            apo.bypass()
            return apo.status()

    def open_profile_folder(self):
        import os

        if not apo.SAVED.is_file():
            raise RuntimeError("Run a calibration first.")
        os.startfile(apo.DATA)

    def _shutdown(self):
        self.stop()
        deadline = time.monotonic() + 2
        while self.status()["running"] and time.monotonic() < deadline:
            time.sleep(0.02)
