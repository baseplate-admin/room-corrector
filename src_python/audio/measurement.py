import math

import numpy as np
from scipy.signal import correlate, resample_poly
from scipy.ndimage import median_filter


def measure(samples, output_rate, recording, rate, lfe):
    if not np.isfinite(recording).all() or np.max(np.abs(recording)) >= 0.98:
        raise ValueError("The microphone clipped. Lower the input gain or sweep level.")
    divisor = math.gcd(rate, output_rate)
    sweep = resample_poly(samples, rate // divisor, output_rate // divisor)
    baseline = recording[: int(0.3 * rate)].astype("float64")
    recording = recording.astype("float64") - np.mean(baseline)
    baseline -= np.mean(baseline)
    correlation = correlate(recording, sweep, mode="valid", method="fft")
    start = int(0.35 * rate)
    if len(correlation) <= start:
        raise ValueError("The microphone recording was too short.")
    peak = int(np.argmax(np.abs(correlation[start:]))) + start
    peak_value = abs(correlation[peak])
    baseline_correlation = correlate(baseline, sweep, mode="full", method="fft")
    if peak_value <= max(
        np.max(np.abs(baseline_correlation)) * 3, np.linalg.norm(sweep) * 1e-5
    ):
        raise ValueError(
            "No clear sweep reached the microphone. Check routing and input channel."
        )

    # Keep the recorded response and room decay, with short fades at the window edges.
    heard = recording[
        max(0, peak - int(0.12 * rate)) : peak + len(sweep) + int(0.4 * rate)
    ].copy()
    fade = min(len(heard) // 4, int(0.04 * rate))
    ramp = np.linspace(0, 1, fade)
    heard[:fade] *= ramp
    heard[-fade:] *= ramp[::-1]
    fft_size = 1 << (max(len(sweep), len(heard)) - 1).bit_length()
    frequencies = np.fft.rfftfreq(fft_size, 1 / rate)
    ref = np.abs(np.fft.rfft(sweep, fft_size))
    response = np.abs(np.fft.rfft(heard, fft_size))
    noise = np.abs(np.fft.rfft(baseline * np.hanning(len(baseline)), fft_size))
    noise *= np.sqrt(len(heard) / (0.375 * len(baseline)))
    centers = (
        [31.5, 40, 50, 63, 80, 100]
        if lfe
        else [
            50,
            63,
            80,
            100,
            125,
            160,
            200,
            250,
            315,
            400,
            500,
            630,
            800,
            1000,
            1250,
            1600,
            2000,
            2500,
            3150,
            4000,
            5000,
        ]
    )
    levels = []
    for center in centers:
        band = (frequencies >= center / 1.12) & (frequencies <= center * 1.12)
        usable = (
            band
            & (response > np.maximum(noise * 4, 1e-8))
            & (ref > np.max(ref) * 0.005)
        )
        if np.count_nonzero(usable) >= max(2, np.count_nonzero(band) / 2):
            levels.append(
                float(np.median(20 * np.log10(response[usable] / ref[usable])))
            )
        else:
            levels.append(None)
    reference = [
        db
        for hz, db in zip(centers, levels)
        if db is not None and (lfe or 315 <= hz <= 2500)
    ]
    if len(reference) < (3 if lfe else 5):
        raise ValueError(
            "Too few frequency bands rose above the room noise. Check mic gain and routing."
        )
    target = float(np.percentile(reference, 40))
    edges = [20, 160] if lfe else [30, 7500]
    cuts = [
        0 if db is None else round(float(np.clip(target - db, -9, 0)), 1)
        for db in levels
    ]
    return dict(
        frequencies=[edges[0], *centers, edges[1]],
        cuts=[0, *cuts, 0],
        response=[None, *levels, None],
        level=target,
        trim=0.0,
        bands=len(reference),
    )


def match_levels(results, channels):
    mains = [entry for index, entry in results.items() if not channels[index]["lfe"]]
    if mains:
        target = min(entry["level"] for entry in mains)
        for entry in mains:
            entry["trim"] = round(max(-9, target - entry["level"]), 1)


def capture_graph(playback, output_rate, recording, rate, playback_start, baseline):
    duration = max(len(recording) / rate, playback_start + len(playback) / output_rate)

    def envelope(samples, sample_rate, start):
        peak = max(1e-9, float(np.max(np.abs(samples), initial=0)))
        points = []
        for point in range(500):
            first = max(0, round((point * duration / 500 - start) * sample_rate))
            last = max(0, round(((point + 1) * duration / 500 - start) * sample_rate))
            chunk = samples[first:last]
            points.append(round(float(np.max(np.abs(chunk), initial=0)) / peak, 3))
        return points, round(20 * math.log10(peak), 1)

    reference, output_peak = envelope(playback.sum(axis=1), output_rate, playback_start)
    recorded, input_peak = envelope(np.nan_to_num(recording), rate, 0)
    ambient = np.nan_to_num(recording[:round(baseline * rate)])
    ambient_dbfs = round(20 * math.log10(max(float(np.std(ambient)) if len(ambient) else 0, 1e-9)), 1)
    return dict(duration_ms=round(duration * 1000), reference=reference, recorded=recorded,
                input_peak_dbfs=input_peak, output_peak_dbfs=output_peak,
                recorded_seconds=round(len(recording) / rate, 2), ambient_seconds=round(baseline, 2),
                ambient_dbfs=ambient_dbfs)


def input_level_change(recording, rate, tone_start):
    # The repeated tone has the same RMS in these two interior windows.
    levels = []
    for offset in (0.6, 2.6):
        first = round((tone_start + offset) * rate)
        last = first + rate
        if first < 0 or last > len(recording):
            return None
        levels.append(float(np.std(recording[first:last])))
    if min(levels) < 1e-8:
        return None
    return round(20 * math.log10(levels[1] / levels[0]), 1)


def _response_points(bins, band, phases, signal_magnitude, usable, lag, rate):
    sample = []
    for group in np.array_split(np.arange(len(bins)), min(90, len(bins))):
        available = group[usable[group]]
        sample.append(int(available[len(available) // 2] if len(available) else group[len(group) // 2]))
    magnitude = 20 * np.log10(np.maximum(signal_magnitude, 1e-12))
    center = float(np.median(magnitude[usable])) if np.any(usable) else 0
    shifted = band * np.conj(phases) * np.exp(2j * np.pi * bins * lag / rate)
    return dict(
        frequencies=bins[sample].tolist(),
        magnitude=[round(float(magnitude[i] - center), 1) if usable[i] else None for i in sample],
        phase=[round(float(np.degrees(np.angle(shifted[i]))), 1) if usable[i] else None for i in sample],
    )


def _waveform(reference, recorded, rate, lag, correlation, offsets, aligned=None):
    length = round(rate * 0.025)
    # Preserve the full display bandwidth of the 6.2 kHz probe.
    indices = np.linspace(0, length - 1, 420).astype(int)
    graphs = []
    for signal in (reference, recorded, aligned if aligned is not None else np.roll(recorded, -lag)):
        excerpt = signal[indices]
        graphs.append((excerpt / max(np.max(np.abs(excerpt)), 1e-9)).round(3).tolist())
    # Keep the strongest signed value in each display bucket so narrow peaks
    # remain visible even when the full search spans thousands of samples.
    points = []
    scale = max(np.max(np.abs(correlation), initial=0), 1e-12)
    for group in np.array_split(np.arange(len(offsets)), min(300, len(offsets))):
        i = group[np.argmax(np.abs(correlation[group]))]
        points.append([round(float(offsets[i]) * 1000 / rate, 2),
                       round(float(correlation[i]) / scale, 3)])
    return dict(duration_ms=25, reference=graphs[0], recorded=graphs[1], aligned=graphs[2],
                correlation=points, peak_offset_ms=round(lag * 1000 / rate, 2),
                correlation_bounds_ms=[round(float(offsets[0]) * 1000 / rate),
                                       round(float(offsets[-1]) * 1000 / rate)])


def _tone_spectra(recording, rate, start):
    # Measure the real interval between identical periods before taking FFTs.
    # A fractional clock mismatch otherwise pushes strong tones into other channels' bins.
    center = start + round(0.85 * rate)
    length = round(0.45 * rate)
    margin = round(0.004 * rate)
    template = recording[center:center + length]
    lengths = []
    if center >= 0 and len(template) == length:
        for repetition in (1, 2):
            target = center + repetition * rate
            search = recording[target - margin:target + length + margin]
            if len(search) != length + 2 * margin:
                continue
            correlation = correlate(search, template, mode="valid", method="fft")
            peak = int(np.argmax(correlation))
            power = np.linalg.norm(template) * np.linalg.norm(search[peak:peak + length])
            if power <= 1e-12 or correlation[peak] < 0.65 * power or not 0 < peak < 2 * margin:
                continue
            left, middle, right = correlation[peak - 1:peak + 2]
            curvature = left - 2 * middle + right
            fraction = (left - right) / (2 * curvature) if curvature else 0
            lengths.append(rate + (peak - margin + fraction) / repetition)
    period = float(np.median(lengths)) if lengths else rate
    grid = np.arange(rate) * period / rate
    timestamps = np.arange(len(recording))
    spectra = []
    for repetition in (0, 1, 2):
        location = start + (0.75 + repetition) * period
        if location < 0 or location + grid[-1] >= len(recording):
            continue
        block = np.interp(location + grid, timestamps, recording)
        spectra.append(np.fft.rfft(np.roll(block, round(rate * 0.75))))
    return spectra


def compare_layout(sources, output, recording, rate, playback_start, tone_start, temperature, capture_error,
                   baseline=0.5):
    clean = np.nan_to_num(recording).astype("float64")
    if not np.isfinite(recording).all() or np.max(np.abs(clean), initial=0) >= 0.98:
        capture_error = "The microphone clipped."
    start = round((playback_start + tone_start) * rate)
    spectra = _tone_spectra(clean, rate, start)
    level_change = input_level_change(clean, rate, playback_start + tone_start)
    stable_level = level_change is not None and abs(level_change) < 3
    ambient = clean[:min(rate, round(baseline * rate))]
    if len(ambient) >= 4:
        window = np.hanning(len(ambient))
        power = np.abs(np.fft.rfft((ambient - np.mean(ambient)) * window, n=rate)) ** 2
        ambient_power = median_filter(power, size=9) * rate / np.dot(window, window)
    else:
        ambient_power = np.zeros(rate // 2 + 1)
    accepted, readings, levels = {}, {}, {}
    mains = set()
    used = np.concatenate([source[0] for source in sources.values()])
    for index, (bins, phases, gain) in sources.items():
        name = output["channels"][index]["name"]
        is_lfe = output["channels"][index]["lfe"]
        if not is_lfe:
            mains.add(name)
        observations = []
        confirmed = []
        band_levels, signs = [], []
        best_trace = None
        best_score = -1
        reason = capture_error or "The recording did not contain enough of the composite tone."
        template = np.zeros(rate // 2 + 1, dtype="complex128")
        template[bins] = phases
        reference = np.fft.irfft(template, n=rate)
        allowed = np.arange(-round(rate * 0.085), round(rate * 0.085) + 1)
        guard = round(rate * (0.028 if is_lfe else 0.002))
        for spectrum in spectra:
            band = spectrum[bins]
            nearby = np.arange(bins.min(), bins.max() + 1)
            unused = nearby[~np.isin(nearby, used)]
            live_power = float(np.median(np.abs(spectrum[unused]) ** 2)) / math.log(2)
            noise_power = np.maximum(ambient_power[bins], live_power)
            signal_magnitude = np.sqrt(np.maximum(np.abs(band) ** 2 - noise_power, 0))
            usable = (np.abs(band) ** 2 >= 4 * noise_power) & (signal_magnitude > 1e-12)
            filtered = np.zeros_like(template)
            filtered[bins] = band
            isolated = np.fft.irfft(filtered, n=rate)
            # Noise-dominated bins should contribute less to the delay estimate.
            weight = signal_magnitude ** 2 / np.maximum(np.abs(band) ** 2, 1e-24)
            weighted = np.zeros_like(template)
            weighted[bins] = band * np.conj(phases) * weight
            matched = np.fft.irfft(weighted, n=rate)[allowed]
            peak = int(np.argmax(np.abs(matched)))
            lag = int(allowed[peak])
            score = abs(matched[peak]) / max(np.linalg.norm(isolated) * np.linalg.norm(reference), 1e-12)
            if score > best_score:
                best_score = score
                best_trace = _waveform(reference, isolated, rate, lag, matched, allowed)
                best_trace["spectrum"] = _response_points(
                    bins, band, phases, signal_magnitude, usable, lag, rate
                )
            if capture_error:
                continue
            noise_bin = float(np.median(np.sqrt(noise_power)))
            spectral_ratio = float(np.median(np.abs(band))) / max(noise_bin, 1e-12)
            match_ratio = abs(matched[peak]) / max(float(np.std(matched)), 1e-12)
            detectable = spectral_ratio >= (1.7 if is_lfe else 1.30)
            detectable |= not is_lfe and match_ratio >= 7 and score >= 0.09
            if not detectable or abs(matched[peak]) <= 1e-12:
                reason = "No identifiable signal in this speaker's assigned frequencies."
                continue
            competing = np.max(np.abs(matched[np.abs(allowed - lag) > guard]), initial=0)
            agreed = True
            if not is_lfe:
                # An apparent peak must also be present in independent bins
                # spread across the same band. Sparse-bin sidelobes rarely agree.
                for subset in (slice(0, None, 2), slice(1, None, 2)):
                    independent = np.zeros_like(weighted)
                    independent[bins[subset]] = weighted[bins[subset]]
                    check = np.fft.irfft(independent, n=rate)[allowed]
                    check_peak = int(np.argmax(np.abs(check)))
                    if abs(int(allowed[check_peak]) - lag) > round(0.0008 * rate):
                        agreed = False
                        break
            observations.append(lag / rate)
            if agreed and score >= 0.12 and competing < abs(matched[peak]) * 0.80:
                confirmed.append(lag / rate)
            signs.append(np.sign(matched[peak]))
            mids = (bins >= 450) & (bins <= 2500)
            if stable_level and np.count_nonzero(mids & usable) >= max(12, np.count_nonzero(mids) * 0.6):
                ratio = float(np.median(signal_magnitude[mids & usable])) / (gain * rate / output["rate"])
                if ratio > 0:
                    band_levels.append(20 * math.log10(ratio))
        readings[name] = dict(meters=None, delay_ms=None, error=reason, waveform=best_trace)
        if not observations:
            continue
        if len(band_levels) >= 2 and max(band_levels) - min(band_levels) < 3:
            levels[name] = float(np.median(band_levels))
        confirmed.sort()
        consistent = [pair for pair in zip(confirmed, confirmed[1:]) if pair[1] - pair[0] <= 0.0015]
        if consistent:
            left, right = min(consistent, key=lambda pair: pair[1] - pair[0])
            accepted[name] = (left + right) / 2
        else:
            readings[name].update(error=None, low_confidence=True)
            continue
        readings[name]["error"] = None
        readings[name]["low_confidence"] = False
        if consistent and len(signs) >= 2 and all(sign == signs[0] for sign in signs) and not is_lfe:
            readings[name]["polarity"] = "inverted" if signs[0] < 0 else "normal"

    return _relative_results(accepted, readings, levels, mains, temperature)


def _relative_results(accepted, readings, levels, mains, temperature, approximate=None):
    reliable = {name: arrival for name, arrival in accepted.items()
                if name in mains and not readings[name]["low_confidence"]}
    estimated = {name: arrival for name, arrival in (approximate or {}).items() if name in mains}
    all_arrivals = {**estimated, **reliable}
    speed = 331.3 * math.sqrt(1 + temperature / 273.15)
    if len(reliable) >= 2:
        origin = min(reliable.values())
        latest = max(reliable.values())
        for name, arrival in reliable.items():
            delta = arrival - origin
            readings[name].update(meters=round(speed * delta, 2), delay_ms=round(delta * 1000, 2),
                                  add_delay_ms=round((latest - arrival) * 1000, 2))
    if len(all_arrivals) >= 2:
        origin = min(reliable.values()) if reliable else min(all_arrivals.values())
        for name, arrival in all_arrivals.items():
            if readings[name]["meters"] is None:
                delta = arrival - origin
                readings[name].update(meters=round(speed * delta, 2), delay_ms=round(delta * 1000, 2),
                                      low_confidence=True)
    if len(levels) >= 2:
        quietest = min(levels.values())
        for name, level in levels.items():
            readings[name]["trim_db"] = round(max(-9, quietest - level), 1)
    return readings


def compare_rising_sweeps(slots, output, recording, rate, playback_start, temperature, capture_error,
                          baseline):
    clean = np.nan_to_num(recording).astype("float64")
    if not np.isfinite(recording).all() or np.max(np.abs(clean), initial=0) >= 0.98:
        capture_error = "The microphone clipped."
    quiet = clean[:round(baseline * rate)]
    if len(quiet):
        clean -= np.mean(quiet)
    noise = float(np.std(quiet)) if len(quiet) else 0
    divisor = math.gcd(output["rate"], rate)
    observations, readings, accepted, approximate, levels = {}, {}, {}, {}, {}
    mains = {channel["name"] for channel in output["channels"] if not channel["lfe"]}
    candidates, shared_candidates, trace_scores = [], [], {}

    # Windows can report the DAC buffer time well before a receiver or other
    # processing actually emits sound. Search broadly, then find the repeated
    # cluster shared by the main speakers before comparing their distances.
    for index, start, samples in slots:
        name = output["channels"][index]["name"]
        row = readings.setdefault(name, dict(meters=None, delay_ms=None, error=capture_error))
        reference = resample_poly(samples, rate // divisor, output["rate"] // divisor)
        nominal = round((playback_start + start) * rate)
        first = max(0, nominal - round(0.125 * rate))
        stop = nominal + len(reference) + round(0.43 * rate)
        heard = clean[first:stop]
        if len(heard) < len(reference):
            row["error"] = capture_error or "The sweep was outside the recording."
            continue
        correlation = correlate(heard, reference, mode="valid", method="fft")
        offsets = np.arange(len(correlation)) + first - nominal
        energy = np.concatenate(([0.0], np.cumsum(heard**2)))
        power = np.sqrt(np.maximum(energy[len(reference):] - energy[:-len(reference)], 0))
        scores = np.abs(correlation) / np.maximum(power * np.linalg.norm(reference), 1e-12)
        scores[power <= max(noise * 2.5, 1e-8) * np.sqrt(len(reference))] = 0
        peak = int(np.argmax(scores))
        if name in mains and scores[peak] >= 0.075:
            shared_candidates.append(int(offsets[peak]))
        candidates.append((index, name, reference, nominal, heard, correlation, offsets, scores))

    if shared_candidates:
        offsets = np.array(shared_candidates)
        anchor = max(offsets, key=lambda value: np.count_nonzero(abs(offsets - value) <= 0.032 * rate))
        shared = int(np.median(offsets[abs(offsets - anchor) <= 0.032 * rate]))
    else:
        shared = None

    for index, name, reference, nominal, heard, correlation, offsets, scores in candidates:
        lfe = output["channels"][index]["lfe"]
        row = readings[name]
        candidates_near = np.flatnonzero(abs(offsets - shared) <= (0.095 if lfe else 0.055) * rate) if shared is not None else np.arange(len(offsets))
        proposed = candidates_near[np.argmax(scores[candidates_near])] if len(candidates_near) else int(np.argmax(scores))
        peak = int(proposed if scores[proposed] > 0 else np.argmax(np.abs(correlation)))
        lag = int(offsets[peak])
        aligned = heard[peak:peak + len(reference)]
        unaligned = clean[max(0, nominal):max(0, nominal + len(reference))]
        if len(unaligned) < len(reference):
            leading = min(len(reference) - len(unaligned), max(0, -nominal))
            unaligned = np.pad(unaligned, (leading, len(reference) - len(unaligned) - leading))
        score = float(scores[peak])
        trace = _waveform(reference, unaligned, rate, lag, correlation, offsets, aligned)
        if score > trace_scores.get(name, -1):
            row["waveform"] = trace
            trace_scores[name] = score
        if capture_error or score < 0.055:
            row["error"] = capture_error or (
                "No usable bass sweep reached the microphone." if lfe else "The rising sweep did not match clearly."
            )
            continue
        guard = round(rate * (0.025 if lfe else 0.002))
        nearby = candidates_near[abs(offsets[candidates_near] - lag) > guard]
        competing = np.max(scores[nearby], initial=0)
        at_boundary = min(lag - offsets[0], offsets[-1] - lag) < round(rate * 0.004)
        confident = not at_boundary and score >= 0.13 and competing < score * 0.85
        transmitted = np.fft.rfft(reference, n=rate)
        received = np.fft.rfft(aligned, n=rate)
        low, high = (42, 120) if lfe else (400, min(6000, int(rate * 0.35)))
        bins = np.arange(low, high + 1)
        expected = np.abs(transmitted[bins])
        measured = np.abs(received[bins])
        usable = (expected > np.max(expected) * 0.08) & (measured > 4 * noise * np.sqrt(len(reference)))
        transfer = measured / np.maximum(expected, 1e-12)
        trace["spectrum"] = _response_points(
            bins, received[bins], transmitted[bins] / np.maximum(expected, 1e-12),
            transfer, usable, 0, rate
        )
        mid = usable & (bins >= 450) & (bins <= 2500)
        gain = float(np.median(transfer[mid])) if np.count_nonzero(mid) > 100 else None
        level = 20 * math.log10(gain) if gain and gain > 0 else None
        observations.setdefault(name, []).append(
            (lag / rate, level, float(np.sign(correlation[peak])), confident, score)
        )
        row["error"] = None

    for name, values in observations.items():
        row = readings[name]
        row.update(error=None, low_confidence=True)
        if name not in mains:
            continue
        if len(values) == 2 and abs(values[0][0] - values[1][0]) <= 0.0015:
            left, right = values
            arrival = (left[0] + right[0]) / 2
            if left[3] and right[3]:
                accepted[name] = arrival
                row["low_confidence"] = False
                if left[2] == right[2]:
                    row["polarity"] = "inverted" if left[2] < 0 else "normal"
            else:
                approximate[name] = arrival
            if left[1] is not None and right[1] is not None and abs(left[1] - right[1]) < 3:
                levels[name] = (left[1] + right[1]) / 2
        else:
            approximate[name] = max(values, key=lambda value: value[4])[0]
    return _relative_results(accepted, readings, levels, mains, temperature, approximate)
