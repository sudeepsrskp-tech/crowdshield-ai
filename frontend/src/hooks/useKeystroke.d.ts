export interface KeystrokeFeatures {
  key_count: number
  avg_dwell_ms: number
  avg_flight_ms: number
  avg_total_ms: number
  pace_ms_per_key: number
  pause_count: number
  avg_pause_ms: number
  backspace_count: number
  long_press_count: number
  max_dwell_ms: number
}

export declare const EMPTY_FEATURES: KeystrokeFeatures
export declare function solvePow(
  sample: KeystrokeFeatures,
  email: string,
  difficulty?: number,
): Promise<number>
