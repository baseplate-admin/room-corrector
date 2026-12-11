import { createFileRoute } from '@tanstack/react-router';
import { useEffect, useState } from 'react';
import { AudioLines, Play, Square } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import type { Bridge, MeasurementSignal, Profile, Task } from '@/bridge';
import { readyBridge } from '@/bridge';
import { RealtekValues, SpeakerLayout } from '@/components/speaker-layout';

export const Route = createFileRoute('/')({ component: Home });

const emptyTask: Task = { running: false, message: '', completed: 0, total: 0, results: [],
    distance_output: null, ranges: {}, capture_graph: null, range_message: "", calibration_output: null };
type Setup = Awaited<ReturnType<Bridge['setup']>>;

function Home() {
    const [bridge, setBridge] = useState(readyBridge);
    const [setup, setSetup] = useState<Setup>();
    const [profile, setProfile] = useState<Profile>();
    const [task, setTask] = useState(emptyTask);
    const [outputId, setOutput] = useState(-1);
    const [micId, setMic] = useState(-1);
    const [micChannel, setMicChannel] = useState(0);
    const [testChannel, setTestChannel] = useState(0);
    const [selected, setSelected] = useState<number[]>([]);
    const [autoApply, setAutoApply] = useState(false);
    const [level, setLevel] = useState(-32);
    const [temperature, setTemperature] = useState('20');
    const [signal, setSignal] = useState<MeasurementSignal>('rising');
    const [pending, setPending] = useState(false);
    const [error, setError] = useState('');
    const output = setup?.outputs.find((item) => item.id === outputId);
    const mic = setup?.microphones.find((item) => item.id === micId);
    const busy = pending || task.running;
    const degrees = Number(temperature);
    const validTemperature = temperature.trim() !== '' && degrees >= -20 && degrees <= 50;
    const hasMeasurement = !!output && task.distance_output === output.guid;
    const readings = hasMeasurement ? task.ranges : {};
    const realtek = output?.name.toLowerCase().includes('realtek');

    function selectOutput(data: Setup, id: number) {
        const device = data.outputs.find((item) => item.id === id);
        const speakers = device?.channels ?? [];
        const rear = speakers.findIndex(({ name }) => name.startsWith('Rear') || name.startsWith('Side'));
        setOutput(id);
        setSelected(speakers.map((_, position) => position));
        setTestChannel(Math.max(0, rear));
    }

    useEffect(() => {
        let connected = false;
        const ready = () => {
            const api = readyBridge();
            if (!api || connected) return;
            connected = true;
            setError('');
            setBridge(api);
        };
        window.addEventListener('pywebviewready', ready);
        ready();
        const timeout = window.setTimeout(() => {
            ready();
            if (!connected) setError('The desktop audio bridge did not start. Close and reopen Room Corrector.');
        }, 8000);
        return () => {
            window.removeEventListener('pywebviewready', ready);
            window.clearTimeout(timeout);
        };
    }, []);

    useEffect(() => {
        if (!bridge) return;
        let live = true;
        bridge.setup().then((data) => {
            if (!live) return;
            setSetup(data);
            setProfile(data.apo);
            const initialOutput = data.outputs.find(({ id }) => id === data.default_output) ?? data.outputs[0];
            const initialMic = data.microphones.find(({ id }) => id === data.default_input) ?? data.microphones[0];
            selectOutput(data, initialOutput?.id ?? -1);
            setMic(initialMic?.id ?? -1);
        }).catch((cause) => { if (live) setError(String(cause.message ?? cause)); });
        return () => { live = false; };
    }, [bridge]);

    useEffect(() => {
        if (!bridge || !task.running) return;
        let active = true;
        async function poll() {
            try {
                const next = await bridge!.status();
                if (!active) return;
                setTask(next);
                if (!next.running) setProfile((await bridge!.setup()).apo);
            } catch (cause) {
                if (active) setError(cause instanceof Error ? cause.message : String(cause));
            }
        }
        const timer = window.setInterval(poll, 300);
        return () => { active = false; window.clearInterval(timer); };
    }, [bridge, task.running]);

    async function run(action: (api: Bridge) => Promise<void>) {
        if (!bridge) return;
        setError('');
        setPending(true);
        try {
            await action(bridge);
        } catch (cause) {
            setError(cause instanceof Error ? cause.message : String(cause));
        } finally {
            setPending(false);
        }
    }

    return (
        <main className="mx-auto max-w-6xl px-7 pt-8 pb-10">
            <h1 className="text-3xl font-semibold tracking-tight">Speaker calibration</h1>
            <p className="mt-2 text-sm text-muted-foreground">Measure speaker levels and arrival times from your listening position.</p>
            {!setup && !error && <p className="mt-5 text-sm" role="status">Waiting for the desktop audio bridge...</p>}
            <div className="mt-7 grid grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)] items-start gap-5">
                <Card>
                    <CardHeader><CardTitle>Audio setup</CardTitle></CardHeader>
                    <CardContent className="space-y-4">
                        <label className="control">Windows output
                            <select value={outputId} disabled={busy || !setup?.outputs.length}
                                onChange={(event) => setup && selectOutput(setup, Number(event.target.value))}>
                                {!setup?.outputs.length && <option value={-1}>No supported output found</option>}
                                {setup?.outputs.map((item) => <option key={item.id} value={item.id}>{item.name} ({item.count} ch)</option>)}
                            </select>
                        </label>
                        <label className="control">Measurement microphone
                            <select value={micId} disabled={busy || !setup?.microphones.length}
                                onChange={(event) => { setMic(Number(event.target.value)); setMicChannel(0); }}>
                                {!setup?.microphones.length && <option value={-1}>No microphone found</option>}
                                {setup?.microphones.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
                            </select>
                        </label>
                        {(mic?.count ?? 0) > 1 && <label className="control">Microphone input channel
                            <select disabled={busy} value={micChannel} onChange={(event) => setMicChannel(Number(event.target.value))}>
                                {Array.from({ length: mic!.count }, (_, i) => <option key={i} value={i}>Input {i + 1}</option>)}
                            </select>
                        </label>}
                        <label className="control">Test and sweep level ({level} dBFS)
                            <input type="range" min={-45} max={-20} value={level} disabled={busy}
                                onChange={(event) => setLevel(Number(event.target.value))} />
                        </label>
                        <fieldset disabled={busy || !output} className="flex items-end gap-2">
                            <label className="control min-w-0 flex-1">Identify speaker
                                <select value={testChannel} onChange={(event) => setTestChannel(Number(event.target.value))}>
                                    {output?.channels.map(({ name }, i) => <option key={name} value={i}>{name}</option>)}
                                </select>
                            </label>
                            <Button variant="outline" onClick={() => void run(async (api) => {
                                await api.test(outputId, testChannel, level);
                                setTask(await api.status());
                            })}><Play /> Play tone</Button>
                        </fieldset>
                    </CardContent>
                </Card>
                <div className="space-y-5">
                    <Card>
                        <CardHeader><CardTitle>{realtek ? 'Realtek Room Correction' : 'Automatic measurement'}</CardTitle></CardHeader>
                        <CardContent className="space-y-4">
                            <p className="text-sm text-muted-foreground">Place the mic at ear height, pause other audio, and start with your playback volume low.</p>
                            <fieldset disabled={busy} className="grid grid-cols-2 gap-2">
                                <legend className="mb-2 text-sm font-medium">Speakers to measure</legend>
                                {output?.channels.map(({ name }, i) => (
                                    <label key={name} className="flex items-center gap-2 rounded-md border px-2.5 py-2 text-sm">
                                        <input type="checkbox" checked={selected.includes(i)}
                                            onChange={(event) => setSelected(event.target.checked ? [...selected, i].sort((a, b) => a - b) : selected.filter((value) => value !== i))} />
                                        {name}
                                    </label>
                                ))}
                            </fieldset>
                            <label className="control">Room temperature (degrees Celsius)
                                <input className="rounded-md border px-2 py-1.5" type="number" min="-20" max="50" step="0.1"
                                    value={temperature} disabled={busy} onChange={(event) => setTemperature(event.target.value)} />
                            </label>
                            <label className="control">Test signal
                                <select disabled={busy} value={signal} onChange={(event) =>
                                    setSignal(event.target.value === 'simultaneous' ? 'simultaneous' : 'rising')}>
                                    <option value="rising">Rising sine sweep per speaker</option>
                                    <option value="simultaneous">Simultaneous multi-tone</option>
                                </select>
                            </label>
                            <div className="flex flex-wrap gap-2">
                                <Button disabled={busy || !mic || selected.length < 2 || !validTemperature || profile?.configured}
                                    onClick={() => void run(async (api) => {
                                        await api.range_speakers(outputId, micId, micChannel, selected, level, degrees, signal);
                                        setTask(await api.status());
                                    })}><AudioLines /> {realtek ? 'Measure for Realtek' : 'Measure speakers'}</Button>
                                <Button variant="outline" disabled={!task.running || pending}
                                    onClick={() => void run((api) => api.stop())}><Square /> Stop</Button>
                            </div>
                            {task.total > 0 && <progress aria-label="Audio task progress" value={task.completed} max={task.total} className="w-full" />}
                            <p role="status" className="text-sm text-muted-foreground">{task.message || 'Ready for a speaker test or calibration.'}</p>
                            {error && <p role="alert" className="break-words text-sm text-red-300">{error}</p>}
                        </CardContent>
                        {realtek && output && hasMeasurement && !task.running &&
                            <RealtekValues key={output.guid} output={output} readings={readings} />}
                    </Card>
                    <Card>
                        <CardHeader><CardTitle>Windows EQ via Equalizer APO</CardTitle></CardHeader>
                        <CardContent className="space-y-3">
                            <p className="text-sm text-muted-foreground">{profile?.message}</p>
                            {profile?.installed && <label className="flex items-center gap-2 text-sm">
                                <input type="checkbox" checked={autoApply} disabled={busy}
                                    onChange={(event) => setAutoApply(event.target.checked)} />
                                Apply after generating the EQ profile
                            </label>}
                            <div className="flex flex-wrap gap-2">
                                <Button variant="outline" disabled={busy || !mic || !selected.length || profile?.configured}
                                    onClick={() => void run(async (api) => {
                                        await api.calibrate(outputId, micId, micChannel, selected, level, autoApply);
                                        setTask(await api.status());
                                    })}>Generate EQ profile</Button>
                                <Button variant="secondary" disabled={busy || !profile?.installed || !profile.saved}
                                    onClick={() => void run(async (api) => setProfile(await api.apply_profile()))}>Apply saved profile</Button>
                                <Button variant="outline" disabled={busy || !profile?.configured}
                                    onClick={() => void run(async (api) => setProfile(await api.bypass_profile()))}>Bypass</Button>
                                <Button variant="ghost" disabled={busy || !profile?.saved}
                                    onClick={() => void run((api) => api.open_profile_folder())}>Open profile folder</Button>
                            </div>
                        </CardContent>
                    </Card>
                </div>
            </div>
            {output && bridge && <SpeakerLayout key={output.guid} output={output}
                channel={testChannel} choose={setTestChannel} busy={busy}
                readings={readings}
                captureGraph={hasMeasurement ? task.capture_graph : null}
                rangingStatus={hasMeasurement ? task.range_message : ''}
                onTest={() => run(async (api) => {
                    await api.test(outputId, testChannel, level);
                    setTask(await api.status());
                })}
            />}
            {task.calibration_output === output?.guid && task.results.length > 0 && <Card className="mt-5">
                <CardHeader><CardTitle>Calibration results</CardTitle></CardHeader>
                <CardContent>
                    <table className="w-full text-left text-sm">
                        <thead className="text-muted-foreground"><tr><th>Speaker</th><th>Level trim</th><th>Largest EQ cut</th></tr></thead>
                        <tbody>{task.results.map((row) => <tr key={row.name} className="border-t">
                            <td className="py-2">{row.name}</td><td>{row.trim.toFixed(1)} dB</td>
                            <td>{Math.min(...row.cuts).toFixed(1)} dB</td>
                        </tr>)}</tbody>
                    </table>
                </CardContent>
            </Card>}
        </main>
    );
}
