import { useState } from 'react';
import { MapPin, Play, Speaker } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import type { CaptureGraph, Output, RangeReading, Waveform } from '@/bridge';

const bearings: Record<string, number> = {
    'Front left': -42, 'Front right': 42, Center: 0, 'Subwoofer (LFE)': 68,
    'Rear left': -140, 'Rear right': 140, 'Rear center': 180,
    'Side left': -90, 'Side right': 90,
    'Front left of center': -22, 'Front right of center': 22, 'Top center': 105,
    'Top front left': -58, 'Top front center': 12, 'Top front right': 55,
    'Top rear left': -155, 'Top rear center': 166, 'Top rear right': 151,
};
const format = (meters: number) => (meters > 0 ? '+' : '') + meters.toFixed(2) + ' m';

function SignalComparison({ waveform, ambientSeconds }: { waveform: Waveform; ambientSeconds?: number }) {
    const [align, setAlign] = useState(false);
    const overview = ambientSeconds !== undefined;
    const aligned = !overview && align && waveform.aligned;
    const recorded = aligned || waveform.recorded;
    const points = (values: number[]) => values.map((value, index) =>
        (index * 440 / (values.length - 1)).toFixed(2) + ',' + (52 - value * 43).toFixed(2)).join(' ');
    return (
        <figure className="rounded-lg border bg-background p-3">
            <figcaption className="mb-2 text-sm font-medium">{overview ? 'Full recording' : 'Speaker signal comparison'}</figcaption>
            <div className="mb-2 flex flex-wrap gap-3 text-xs">
                <span className="text-sky-300">Generated tone</span>
                <span className="text-amber-300">Microphone recording</span>
            </div>
            {waveform.aligned && <label className="mb-2 flex items-center gap-2 text-xs">
                <input type="checkbox" checked={align} onChange={(event) => setAlign(event.target.checked)} />
                Shift recording to the detected peak
            </label>}
            <svg viewBox="0 0 440 104" className="w-full" role="img"
                aria-label="Generated and recorded audio traces">
                {ambientSeconds !== undefined && <rect width={440 * ambientSeconds * 1000 / waveform.duration_ms} height="104" className="fill-sky-800/30" />}
                <path d="M0 52H440 M110 5V99 M220 5V99 M330 5V99" className="stroke-border" fill="none" />
                <polyline points={points(waveform.reference)} className="stroke-sky-400" fill="none" strokeWidth="1.4" />
                <polyline points={points(recorded)} className="stroke-amber-300" fill="none" strokeWidth="1.4" />
            </svg>
            <div className="flex justify-between text-xs text-muted-foreground"><span>{overview ? '0 s' : '0 ms'}</span><span>{overview ? (waveform.duration_ms / 1000).toFixed(2) + ' s' : waveform.duration_ms + ' ms'}</span></div>
            <p className="mt-2 text-xs text-muted-foreground">{overview ? 'Peak envelopes, scaled separately for visibility.' : aligned
                ? 'The mic trace is shifted by the detected offset. Each trace has its own scale.'
                : 'The mic trace keeps its measured offset. Each trace has its own scale.'}</p>
        </figure>
    );
}

function ArrivalCorrelation({ waveform }: { waveform: Waveform }) {
    if (!waveform.correlation || waveform.peak_offset_ms === undefined) return null;
    const [lower, upper] = waveform.correlation_bounds_ms ?? [-85, 85];
    const x = (offset: number) => (offset - lower) * 440 / Math.max(1, upper - lower);
    const trace = waveform.correlation.map(([offset, score]) =>
        x(offset).toFixed(1) + ',' + (45 - score * 39).toFixed(1)).join(' ');
    const hasPeak = waveform.correlation.some(([, score]) => score !== 0);
    const peak = x(waveform.peak_offset_ms);
    return (
        <figure className="space-y-1 rounded-lg border bg-background p-3">
            <figcaption className="text-sm font-medium">Arrival match by time offset</figcaption>
            <svg viewBox="0 0 440 90" className="w-full" role="img" aria-label="Signed correlation against time offset">
                <path d={'M0 45H440 M' + x(0) + ' 6V84'} className="stroke-border" />
                {hasPeak && <path d={'M' + peak + ' 4V86'} className="stroke-amber-400" />}
                <polyline points={trace} className="stroke-sky-400" fill="none" />
            </svg>
            <div className="flex justify-between text-xs text-muted-foreground">
                <span>{lower} ms</span><span>{upper} ms</span>
            </div>
            {hasPeak && <p className="text-xs text-muted-foreground">
                Selected match {waveform.peak_offset_ms.toFixed(2)} ms. This offset includes device timing.
            </p>}
        </figure>
    );
}

function FrequencyResponse({ spectrum }: { spectrum: NonNullable<Waveform['spectrum']> }) {
    const first = Math.log(spectrum.frequencies[0]);
    const last = Math.log(spectrum.frequencies[spectrum.frequencies.length - 1]);
    const xs = spectrum.frequencies.map((hz) => 440 * (Math.log(hz) - first) / (last - first));
    const magnitudeRange = Math.max(6, ...spectrum.magnitude.map((value) => Math.abs(value ?? 0)));
    const response = spectrum.magnitude.map((value, i) => {
        if (value === null) return '';
        const command = i === 0 || spectrum.magnitude[i - 1] === null ? 'M' : 'L';
        const y = 38 - value * 34 / magnitudeRange;
        return command + xs[i].toFixed(1) + ' ' + y.toFixed(1);
    }).join(' ');
    return (
        <figure className="space-y-1 rounded-lg border bg-background p-3">
            <figcaption className="text-sm font-medium">Frequency response</figcaption>
            <p className="text-xs text-sky-300">Magnitude (dB relative to this speaker's median)</p>
            <svg viewBox="0 0 440 76" className="w-full" role="img" aria-label="Relative magnitude by frequency">
                <path d="M0 38H440" className="stroke-border" />
                <path d={response} className="stroke-sky-400" fill="none" />
                {spectrum.magnitude.map((value, i) => value !== null && <circle key={i}
                    cx={xs[i]} cy={38 - value * 34 / magnitudeRange} r="1.2" className="fill-sky-400" />)}
            </svg>
            <p className="text-xs text-amber-300">Phase after time alignment (-180 to +180 degrees)</p>
            <svg viewBox="0 0 440 76" className="w-full" role="img" aria-label="Phase after removing the matched arrival delay">
                <path d="M0 38H440" className="stroke-border" />
                {spectrum.phase.map((degrees, i) => degrees !== null && <circle key={i} cx={xs[i]} cy={38 - degrees * 34 / 180} r="1.5" className="fill-amber-300" />)}
            </svg>
            <div className="flex justify-between text-xs text-muted-foreground">
                <span>{spectrum.frequencies[0]} Hz</span><span>{spectrum.frequencies.at(-1)} Hz</span>
            </div>
            <p className="text-xs text-muted-foreground">Bins too close to the noise floor are omitted.</p>
        </figure>
    );
}

export function RealtekValues({ output, readings }: { output: Output; readings: Record<string, RangeReading> }) {
    const [unit, setUnit] = useState<'ft' | 'm'>('ft');
    const [anchor, setAnchor] = useState('');
    const [copyStatus, setCopyStatus] = useState('');
    const rows = output.channels.flatMap(({ name }) =>
        readings[name] ? [{ name, value: readings[name] }] : []);
    const nearest = rows.find(({ value }) => value.delay_ms === 0 && value.add_delay_ms != null)
        ?? rows.find(({ value }) => value.delay_ms === 0);

    const anchorValue = Number(anchor);
    const validAnchor = !!nearest && anchor.trim() !== '' && Number.isFinite(anchorValue) && anchorValue >= 0;
    const scale = unit === 'ft' ? 1 / 0.3048 : 1;
    const settings = rows.map(({ name, value }) => ({
        name,
        distance: value.meters == null ? '' : (value.low_confidence ? '~' : '') +
            ((validAnchor ? anchorValue : 0) + value.meters * scale).toFixed(2) + ' ' + unit,
        gain: value.trim_db == null ? '' : value.trim_db.toFixed(1) + ' dB',
        delay: value.add_delay_ms == null ? '' : value.add_delay_ms.toFixed(2) + ' ms',
    }));
    const hasValues = settings.some(({ distance, gain }) => distance || gain);
    const distanceLabel = validAnchor ? 'Console distance' : 'Offset from nearest';

    async function copy() {
        const header = ['Speaker', distanceLabel, 'Gain'].join('\t');
        const text = [header, ...settings.map((item) => [item.name, item.distance, item.gain].join('\t'))].join('\n');
        try {
            await navigator.clipboard.writeText(text);
            setCopyStatus('Copied.');
        } catch {
            setCopyStatus('Clipboard access was blocked. Select the table and copy it manually.');
        }
    }

    return (
        <CardContent className="space-y-3 border-t pt-4">
            <h3 className="font-semibold">Realtek Room Correction values</h3>
            <p className="text-xs text-muted-foreground">
                Measure with Realtek Room Correction off. Enter the gain settings in Realtek Audio Console,
                then enable Room Correction and compare playback at your listening position.
            </p>
            <div className="flex flex-wrap items-end gap-3">
                <label className="control">Console units
                    <select value={unit} onChange={(event) => {
                        setUnit(event.target.value === 'm' ? 'm' : 'ft');
                        setAnchor('');
                    }}>
                        <option value="ft">Feet</option><option value="m">Meters</option>
                    </select>
                </label>
                {nearest && <label className="control">Console distance for {nearest.name} ({unit})
                    <input type="number" min="0" step="any" className="rounded-md border px-2 py-1.5"
                        value={anchor} onChange={(event) => setAnchor(event.target.value)} />
                </label>}
                <Button variant="outline" size="sm" disabled={!hasValues} onClick={() => void copy()}>Copy values</Button>
            </div>
            <p className="text-xs text-muted-foreground">
                {validAnchor
                    ? 'Distances use your existing console value as the starting point. Round to the increments your console supports.'
                    : nearest
                        ? 'Enter the existing console distance for the nearest speaker to convert the relative offsets into distance entries.'
                        : 'No confirmed distance pair. Check the speaker graphs before retrying.'}
            </p>
            <div className="overflow-x-auto"><table className="w-full text-left text-sm">
                <thead className="text-muted-foreground"><tr>
                    <th>Speaker</th><th>{distanceLabel}</th><th>Gain</th><th>Delay to add</th>
                </tr></thead>
                <tbody>{settings.map((item) => <tr className="border-t" key={item.name}>
                    <td className="py-2">{item.name}</td><td>{item.distance || 'Unavailable'}</td>
                    <td>{item.gain || 'Unavailable'}</td><td>{item.delay || 'Unavailable'}</td>
                </tr>)}</tbody>
            </table></div>
            {copyStatus && <p className="text-xs text-muted-foreground" role="status">{copyStatus}</p>}
        </CardContent>
    );
}

type Props = {
    output: Output; channel: number; choose: (channel: number) => void;
    busy: boolean; rangingStatus: string;
    readings: Record<string, RangeReading>; captureGraph: CaptureGraph | null;
    onTest: () => Promise<void>;
};

export function SpeakerLayout({
    output, channel, choose, busy, readings, captureGraph, rangingStatus, onTest,
}: Props) {
    const name = output.channels[channel]?.name ?? '';
    const reading = readings[name];
    const waveform = reading?.waveform;
    const rearLeft = readings['Rear left']?.delay_ms;
    const rearRight = readings['Rear right']?.delay_ms;

    const positions = output.channels.map((speaker, index) => {
        const reading = readings[speaker.name];
        const distance = reading?.meters ?? undefined;
        const angle = bearings[speaker.name] * Math.PI / 180;
        return { ...speaker, index, reading, distance, angle };
    });
    const markers = positions.map((speaker) => ({
        ...speaker, x: 50 + Math.sin(speaker.angle) * 34, y: 51 - Math.cos(speaker.angle) * 34,
    }));

    return (
        <Card className="mt-5">
            <CardHeader><CardTitle>Speaker layout and distance</CardTitle></CardHeader>
            <CardContent className="grid grid-cols-[minmax(0,1.45fr)_minmax(0,1fr)] items-start gap-5">
                <div>
                    <div className="relative h-[340px] overflow-hidden rounded-lg border bg-background">
                        <span className="absolute left-3 top-3 text-xs font-medium text-muted-foreground">Front of room</span>
                        <svg viewBox="0 0 100 100" preserveAspectRatio="none" className="absolute inset-0 size-full" aria-hidden="true">
                            <ellipse cx="50" cy="51" rx="40" ry="40" className="fill-none stroke-border" strokeWidth=".25" />
                            <ellipse cx="50" cy="51" rx="24" ry="24" className="fill-none stroke-border" strokeWidth=".25" />
                            {markers.map((speaker) => <line key={speaker.name} x1="50" y1="51"
                                x2={speaker.x} y2={speaker.y} strokeWidth=".38"
                                strokeDasharray={speaker.distance === undefined ? '1 1' : undefined}
                                className={channel === speaker.index ? 'stroke-sky-400' : 'stroke-zinc-600'} />)}
                        </svg>
                        <div className="absolute left-1/2 top-[51%] -translate-x-1/2 -translate-y-1/2 rounded-full border bg-card p-2 text-sky-300" title="Listening position">
                            <MapPin aria-hidden="true" className="size-4" />
                            <span className="sr-only">Listening position</span>
                        </div>
                        {markers.map((speaker) => (
                            <button key={speaker.name} type="button" aria-pressed={channel === speaker.index}
                                aria-label={speaker.name + (speaker.distance === undefined ? '' : ', ' + format(speaker.distance))}
                                title={speaker.name} onClick={() => choose(speaker.index)}
                                style={{ left: speaker.x + '%', top: speaker.y + '%' }}
                                className={'absolute flex -translate-x-1/2 -translate-y-1/2 items-center gap-1 rounded-md border px-1.5 py-1 text-xs focus-visible:ring-2 focus-visible:ring-sky-400 ' +
                                    (channel === speaker.index ? 'z-10 border-sky-400 bg-sky-950 text-sky-100' : 'bg-card')}>
                                <Speaker aria-hidden="true" className="size-3.5" />
                                {speaker.distance !== undefined && <span className="whitespace-nowrap">{format(speaker.distance)}</span>}
                            </button>
                        ))}
                    </div>
                    <p className="mt-2 text-xs text-muted-foreground">The diagram shows Windows channel positions. Distances are relative to the earliest confirmed main speaker.</p>
                    {rearLeft != null && rearRight != null && <p className="mt-2 text-xs text-muted-foreground">
                        Rear left-to-right arrival difference {Math.abs(rearLeft - rearRight).toFixed(2)} ms.
                    </p>}
                    <ul className="mt-3 grid grid-cols-2 gap-1.5 text-xs">
                        {positions.map((speaker) => <li key={speaker.name}>
                            <button type="button" aria-pressed={channel === speaker.index}
                                onClick={() => choose(speaker.index)}
                                className={'flex w-full justify-between gap-1 rounded border px-2 py-1.5 text-left ' +
                                    (channel === speaker.index ? 'border-sky-400' : '')}>
                                <span>{speaker.name}{speaker.reading?.trim_db != null && <span className="ml-1 text-muted-foreground">{speaker.reading.trim_db.toFixed(1)} dB</span>}</span>
                                <span className={speaker.reading?.error ? 'text-amber-300' : 'text-muted-foreground'}>
                                    {speaker.reading?.error ? 'No match' : speaker.distance === undefined
                                        ? (speaker.reading?.low_confidence ? 'Uncertain' : '—')
                                        : (speaker.reading?.low_confidence ? '~' : '') + format(speaker.distance)}
                                </span>
                            </button>
                        </li>)}
                    </ul>
                </div>
                <div className="space-y-3">
                    <div className="flex items-center justify-between gap-2">
                        <h3 className="text-sm font-semibold">{name}</h3>
                        <Button variant="outline" size="sm" disabled={busy} onClick={() => void onTest()}><Play /> Play tone</Button>
                    </div>
                    {readings[name]?.error && <p className="text-sm text-amber-300" role="status">{readings[name].error}</p>}
                    {reading?.delay_ms != null && <p className="text-sm font-medium">
                        {reading.delay_ms === 0 ? 'Earliest arrival' : (reading.delay_ms > 0 ? '+' : '') + reading.delay_ms.toFixed(2) + ' ms relative delay'}
                    </p>}
                    {reading?.low_confidence && <p className="text-xs text-amber-300">
                        {reading.meters == null ? 'An ambiguous arrival was detected.' : 'Approximate distance. The sweep match was weak or the repeats disagreed.'}
                    </p>}
                    {output.channels[channel]?.lfe && reading?.waveform && <p className="text-xs text-muted-foreground">LFE timing includes crossover and subwoofer processing. It is excluded from distance and delay estimates.</p>}
                    {(reading?.trim_db != null || reading?.add_delay_ms != null) && <dl className="grid grid-cols-2 gap-2 rounded-lg border p-2 text-sm">
                        {reading.trim_db != null && <div><dt className="text-xs text-muted-foreground">Suggested level trim</dt><dd>{reading.trim_db.toFixed(1)} dB</dd></div>}
                        {reading.add_delay_ms != null && <div><dt className="text-xs text-muted-foreground">Suggested delay to add</dt><dd>{reading.add_delay_ms.toFixed(2)} ms</dd></div>}
                    </dl>}
                    {reading?.polarity === 'inverted' && <p className="text-xs text-amber-300">The matched waveform appears inverted.</p>}
                    {waveform && <>
                        <SignalComparison key={name} waveform={waveform} />
                        <ArrivalCorrelation waveform={waveform} />
                    </>}
                    {waveform?.spectrum && <FrequencyResponse spectrum={waveform.spectrum} />}
                    {captureGraph && <>
                        <SignalComparison waveform={captureGraph} ambientSeconds={captureGraph.ambient_seconds} />
                        <p className="text-xs text-muted-foreground">Room noise {captureGraph.ambient_seconds} s at {captureGraph.ambient_dbfs} dBFS RMS. Microphone peak {captureGraph.input_peak_dbfs} dBFS.</p>
                        {captureGraph.level_change_db != null && Math.abs(captureGraph.level_change_db) >= 3 && <p className="text-xs text-amber-300">
                            Microphone level changed {captureGraph.level_change_db.toFixed(1)} dB while the tone stayed steady. Level trims are unavailable. Check automatic gain or input processing.
                        </p>}
                    </>}
                    {rangingStatus && <p role="status" className="text-sm text-muted-foreground">{rangingStatus}</p>}
                </div>
            </CardContent>
        </Card>
    );
}
