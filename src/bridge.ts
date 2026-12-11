export type Channel = { name: string; lfe: boolean };
export type Device = { id: number; name: string; count: number; rate: number };
export type Output = Device & { guid: string; channels: Channel[] };
export type Waveform = { duration_ms: number; reference: number[]; recorded: number[];
    aligned?: number[]; correlation?: [number, number][]; peak_offset_ms?: number;
    correlation_bounds_ms?: [number, number];
    spectrum?: { frequencies: number[]; magnitude: (number | null)[]; phase: (number | null)[] } };
export type CaptureGraph = Waveform & { input_peak_dbfs: number; output_peak_dbfs: number; recorded_seconds: number; ambient_seconds: number; ambient_dbfs: number; level_change_db: number | null };
export type MeasurementSignal = 'rising' | 'simultaneous';
export type RangeReading = { meters: number | null; delay_ms: number | null; error: string | null; waveform?: Waveform | null; low_confidence?: boolean; trim_db?: number; add_delay_ms?: number; polarity?: "normal" | "inverted" };
export type Profile = { installed: boolean; configured: boolean; saved: boolean; message: string };
export type Result = { name: string; frequencies: number[]; cuts: number[]; trim: number };
export type Task = { running: boolean; message: string; completed: number; total: number; results: Result[];
    distance_output: string | null; ranges: Record<string, RangeReading>; capture_graph: CaptureGraph | null; range_message: string; calibration_output: string | null };

export interface Bridge {
    setup(): Promise<{
        outputs: Output[]; microphones: Device[]; default_output: number;
        default_input: number; apo: Profile;
    }>;
    status(): Promise<Task>;
    test(output: number, speaker: number, level: number): Promise<boolean>;
    calibrate(output: number, microphone: number, input: number, speakers: number[], level: number, autoApply: boolean): Promise<boolean>;
    stop(): Promise<void>;
    apply_profile(): Promise<Profile>;
    bypass_profile(): Promise<Profile>;
    open_profile_folder(): Promise<void>;
    range_speakers(output: number, microphone: number, input: number, channels: number[],
        level: number, temperature: number, method: MeasurementSignal): Promise<boolean>;
}

declare global {
    interface Window { pywebview?: { api?: Partial<Bridge> } }
}

export function readyBridge(): Bridge | undefined {
    const api = window.pywebview?.api;
    // pywebview creates the object before installing its methods.
    return typeof api?.setup === 'function' && typeof api.status === 'function'
        ? api as Bridge
        : undefined;
}
