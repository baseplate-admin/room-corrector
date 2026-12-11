import re
import struct
import time

import numpy as np
import sounddevice as sd
from cffi import FFI

# WAVEFORMATEXTENSIBLE bits in Windows interleave order.
POSITIONS = (
    "Front left",
    "Front right",
    "Center",
    "Subwoofer (LFE)",
    "Rear left",
    "Rear right",
    "Front left of center",
    "Front right of center",
    "Rear center",
    "Side left",
    "Side right",
    "Top center",
    "Top front left",
    "Top front center",
    "Top front right",
    "Top rear left",
    "Top rear center",
    "Top rear right",
)

ffi = FFI()
ffi.cdef("""
    int PaWasapi_GetDeviceMixFormat(void *, unsigned int, int);
    int PaWasapi_GetIMMDevice(int, void **);
    void __stdcall CoTaskMemFree(void *);
""")
pa = ffi.dlopen(sd._libname)
ole = ffi.dlopen("ole32.dll")


def mix_format(index):
    buffer = ffi.new("char[40]")
    size = pa.PaWasapi_GetDeviceMixFormat(buffer, len(buffer), index)
    if size < 16:
        raise RuntimeError("Could not read the Windows audio mix format.")
    data = ffi.buffer(buffer)
    tag, count, rate = struct.unpack_from("<HHI", data)
    mask = struct.unpack_from("<I", data, 20)[0] if tag == 0xFFFE and size >= 24 else 0
    return count, rate, mask


def endpoint_guid(index):
    device = ffi.new("void **")
    if pa.PaWasapi_GetIMMDevice(index, device) or device[0] == ffi.NULL:
        raise RuntimeError("Could not identify the Windows output endpoint.")
    # IMMDevice::GetId follows IUnknown, Activate and OpenPropertyStore.
    vtable = ffi.cast("void ***", device[0])[0]
    get_id = ffi.cast("long (__stdcall *)(void *, wchar_t **)", vtable[5])
    endpoint = ffi.new("wchar_t **")
    if get_id(device[0], endpoint) < 0 or endpoint[0] == ffi.NULL:
        raise RuntimeError("Could not read the Windows output endpoint ID.")
    try:
        match = re.search(r"\{[0-9a-f-]{36}\}$", ffi.string(endpoint[0]), re.I)
        if not match:
            raise RuntimeError("Windows returned an unrecognized output endpoint ID.")
        return match[0]
    finally:
        ole.CoTaskMemFree(endpoint[0])


def devices():
    wasapi = next(h for h in sd.query_hostapis() if h["name"] == "Windows WASAPI")
    outputs, microphones = [], []
    for index in wasapi["devices"]:
        info = sd.query_devices(index)
        count, rate, mask = mix_format(index)
        entry = dict(id=index, name=info["name"], count=count, rate=rate)
        if info["max_output_channels"]:
            mask = mask or {1: 4, 2: 3}.get(count, 0)
            if mask.bit_count() != count or mask >> len(POSITIONS):
                continue
            channels = [
                dict(name=name, lfe=bit == 3)
                for bit, name in enumerate(POSITIONS)
                if mask & (1 << bit)
            ]
            outputs.append(
                dict(entry, guid=endpoint_guid(index), mask=mask, channels=channels)
            )
        if info["max_input_channels"]:
            microphones.append(entry)
    return dict(
        outputs=outputs,
        microphones=microphones,
        default_output=wasapi["default_output_device"],
        default_input=wasapi["default_input_device"],
    )


def output_stream(output, callback):
    settings = sd.WasapiSettings()
    # PortAudio exposes the channel mask field, but sounddevice has no public setter.
    settings._streaminfo.flags |= 1 << 2  # paWinWasapiUseChannelMask
    settings._streaminfo.channelMask = output["mask"]
    return sd.OutputStream(
        device=output["id"],
        channels=output["count"],
        samplerate=output["rate"],
        extra_settings=settings,
        dtype="float32",
        callback=callback,
    )


def tone(rate, low, high, seconds, level):
    t = np.arange(round(rate * seconds)) / rate
    phase = 2 * np.pi * low * t
    if high != low:
        sweep_rate = np.log(high / low) / seconds
        phase = (2 * np.pi * low / sweep_rate) * np.expm1(sweep_rate * t)
    samples = np.sin(phase) * 10 ** (level / 20)
    fade = round(rate * 0.02)
    ramp = np.linspace(0, 1, fade) ** 2
    samples[:fade] *= ramp
    samples[-fade:] *= ramp[::-1]
    return samples.astype("float32")


def play(output, channel, samples, cancel):
    if cancel.is_set():
        raise InterruptedError
    position = 0
    underruns = []

    def render(data, frames, timing, status):
        nonlocal position
        if status.output_underflow:
            underruns.append(True)
        data.fill(0)
        count = min(frames, len(samples) - position)
        data[:count, channel] = samples[position : position + count]
        position += count
        if position == len(samples):
            raise sd.CallbackStop

    stream = output_stream(output, render)
    with stream:
        stream_deadline = time.monotonic() + len(samples) / output["rate"] + 3
        while stream.active:
            if cancel.wait(0.02):
                stream.abort()
                raise InterruptedError
            if time.monotonic() >= stream_deadline:
                stream.abort()
                raise RuntimeError("The Windows output stream timed out.")
    if underruns or position != len(samples):
        raise RuntimeError("Windows dropped audio during playback. Try again.")


def capture_sweep(output, mic, mic_channel, speaker, samples, cancel):
    rate = mic["rate"]
    # Keep the input and output at their native rates. Their clocks are independent.
    recording = np.zeros(
        round((len(samples) / output["rate"] + 4) * rate), dtype="float32"
    )
    position = 0
    overflow = []

    def record(data, frames, timing, status):
        nonlocal position
        if status.input_overflow:
            overflow.append(True)
        count = min(frames, len(recording) - position)
        recording[position : position + count] = data[:count, mic_channel]
        position += count

    def wait_for(target):
        input_deadline = time.monotonic() + 3
        while position < target:
            if cancel.wait(0.02):
                raise InterruptedError
            if time.monotonic() >= input_deadline:
                raise RuntimeError("The microphone stopped delivering audio.")
        if cancel.is_set():
            raise InterruptedError

    with sd.InputStream(
        device=mic["id"],
        channels=mic["count"],
        samplerate=rate,
        dtype="float32",
        callback=record,
    ):
        wait_for(round(rate * 0.4))
        play(output, speaker, samples, cancel)
        wait_for(position + round(rate * 0.55))
    if overflow:
        raise RuntimeError("Windows dropped microphone samples. Try again.")
    return recording[:position]


def ranging_signal(output, mic, channels, level):
    rate = output["rate"]
    frames = rate
    playback = np.zeros((round(rate * 4.5), output["count"]), dtype="float32")
    main_channels = [index for index in channels if not output["channels"][index]["lfe"]]
    main_bins = np.arange(280, min(6200, int(min(rate, mic["rate"]) * 0.4)) + 1)
    # Leave interspersed bins empty to measure leakage and noise during playback.
    main_bins = main_bins[main_bins % 7 != 0]
    rng = np.random.default_rng(42)
    rng.shuffle(main_bins)
    sources = {}
    for index in channels:
        if output["channels"][index]["lfe"]:
            bins = np.arange(26, 122)
            bins = bins[bins % 6 != 0]
        else:
            bins = np.sort(main_bins[main_channels.index(index)::len(main_channels)])
        phases = np.exp(2j * np.pi * rng.random(len(bins)))
        spectrum = np.zeros(frames // 2 + 1, dtype="complex128")
        spectrum[bins] = phases
        cycle = np.fft.irfft(spectrum, n=frames)
        gain = 10 ** (level / 20) / (np.max(np.abs(cycle)) * np.sqrt(len(channels)))
        cycle *= gain
        samples = np.tile(cycle, 4)
        fade = np.linspace(0, 1, round(rate * 0.035)) ** 2
        samples[:len(fade)] *= fade
        samples[-len(fade):] *= fade[::-1]
        first = round(rate * 0.13)
        playback[first:first + len(samples), index] = samples
        sources[index] = (bins, phases, gain)
    return playback, sources, 0.13


def rising_sweep_signal(output, mic, channels, level):
    rate = output["rate"]
    signals = {}
    for index in channels:
        lfe = output["channels"][index]["lfe"]
        low, high = (42, 120) if lfe else (350, min(6500, mic["rate"] * 0.4))
        signals[index] = tone(rate, low, high, 0.65 if lfe else 0.42, level)
    position = round(0.13 * rate)
    slots = []
    for _ in range(2):
        for index, samples in signals.items():
            slots.append((index, position / rate, samples))
            position += len(samples) + round(0.25 * rate)
    playback = np.zeros((position, output["count"]), dtype="float32")
    for index, start, samples in slots:
        first = round(start * rate)
        playback[first:first + len(samples), index] = samples
    return playback, slots


def capture_layout(output, mic, mic_channel, playback, cancel):
    rate = mic["rate"]
    playback_time = len(playback) / output["rate"]
    target = round((playback_time + 2.5) * rate)
    recording = np.zeros(target, dtype="float32")
    position = sent = 0
    input_times = []
    output_times = []
    dropped = []
    error = None

    def record(data, frames, timing, status):
        nonlocal position
        if status.input_overflow:
            dropped.append(True)
        if timing.inputBufferAdcTime > 0:
            input_times.append(timing.inputBufferAdcTime - position / rate)
        count = min(frames, target - position)
        recording[position:position + count] = data[:count, mic_channel]
        position += count
        if position == target:
            raise sd.CallbackStop

    def render(data, frames, timing, status):
        nonlocal sent
        if status.output_underflow:
            dropped.append(True)
        if sent and timing.outputBufferDacTime > 0:
            output_times.append(timing.outputBufferDacTime - sent / output["rate"])
        data.fill(0)
        count = min(frames, len(playback) - sent)
        data[:count] = playback[sent:sent + count]
        sent += count
        if sent == len(playback):
            raise sd.CallbackStop

    output_audio = output_stream(output, render)
    try:
        with sd.InputStream(device=mic["id"], channels=mic["count"], samplerate=rate,
                            dtype="float32", callback=record):
            deadline = time.monotonic() + playback_time + 3
            segment = round(rate / 8)
            baseline = segment * 4
            while True:
                if cancel.wait(0.008):
                    raise InterruptedError
                if time.monotonic() >= deadline:
                    raise RuntimeError("The microphone did not start recording.")
                if position < baseline:
                    continue
                blocks = recording[baseline - 4 * segment:baseline].reshape(4, segment)
                rms = np.std(blocks, axis=1)
                if baseline >= 16 * segment or max(rms) <= max(1.42 * min(rms), 1e-5):
                    break
                baseline += segment
            target = baseline + round((playback_time + 0.15) * rate)
            output_audio.start()
            while position < target:
                if cancel.wait(0.008):
                    raise InterruptedError
                if time.monotonic() >= deadline:
                    error = "The recording was incomplete."
                    break
    finally:
        try:
            output_audio.abort()
        finally:
            output_audio.close()
    if not error and (dropped or sent != len(playback)):
        error = "Windows dropped audio during the test."
    if not input_times or not output_times:
        return recording[:position], baseline / rate, baseline / rate, error or "Windows did not supply audio timestamps."
    return recording[:position], float(np.median(output_times) - np.median(input_times)), baseline / rate, error
