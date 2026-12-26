export const engineDefaults = {
  echo_limit_pct: 20, frequency_sd_hz: 4, frequency_step_hz: 8, frequency_limit_pct: 20,
  compare_spectra:false, refit_weights:true, map_anchor_sd_hz:8, weight_log_sd:.35, spectrum: 'six' as 'single' | 'six' | 'marrow', tesla: .55, starts: 4, repeats: 1, seed: 42, profile_steps: 3,
  draws: 4, pixel_sd_hz: 2, use_fieldmap: false, phase_sign: -1,
  b0_span_hz: 120, b0_sd_hz: 15, spatial_tau: .25,
};
export type Engine = typeof engineDefaults;
type Estimate = {
  conditional_sd?: number | null;
  us: number; local_sd: number | null; map_sd: number | null; spread: number | null;
  interval: { lower: number | null; upper: number | null; closed: boolean };
};
type Prediction = { valid:number; total:number; cortical:number|null; marrow:number|null;
  balanced:number|null; per_sector:number[]|null };
export type Unified = {
  marrow_water_us?:number;
  profile_reference?: {converged:boolean;weights:number[];waters:{bw_us:number;pw_us:number}[]}|null;
  calibration?: {reference_hz?:number;anchor_sd?:number;warnings?:string[]; ppm:number[]; weights:number[]; sd:number[]; ok:boolean; hz:number; water_us:number; fat_us:number}|null;
  validation?: Prediction|null;
  contrast?: {model:Engine['spectrum']; validation:Prediction; converged:boolean; fat:Estimate;
    sectors:Pick<Unified['sectors'][number],'name'|'bw'|'pw'|'hz'|'components'|'reliability'>[]};
  frequency_sd_fitted_hz?: number | null;
  sectors: { frequency_ok?: boolean;
    components?: Record<'bw'|'pw'|'fat',{reliable:boolean;reasons:string[];profile_ok:boolean;
      precision_ok:boolean;amplitude_ok:boolean;frequency_ok:boolean;echo_ok:boolean;
      maximum_pct:number|null;worst_te_us:number|null;max_frequency_pct:number|null}>;
    reliability?: {version:string; reliable:boolean; reasons:string[]; echo_ok:boolean;
      limit_pct:number; maximum_pct:number|null; worst_te_us:number|null; successful:number;
      omitted_te_us:number[]; changes_pct:(number|null)[]};
    sensitivity?: {shift:number;pw_us:number;change_pct:number;ok:boolean;interior:boolean;field_hz:number;marrow_hz:number}[];
    name: string; bw: Estimate; pw: Estimate; stable: boolean; closed: boolean;
    samples?: {index:number;seed:number;bw_us:number;pw_us:number;fat_us:number;hz:number;sd:number|null;
      reliable_bw?:boolean;reliable_pw?:boolean;reliable_fat?:boolean;
      reliable:boolean;converged:boolean;reasons:string[]}[];
    runs?: Record<'bw'|'pw',{values:(number|null)[];quartiles:number[]|null;converged:number}>;
    hz: number; count: number; profiles: Record<'bw'|'pw', {us:number; delta:number; weights?:number[]|null; ok:boolean}[][]> }[];
  engine: Engine; fat: Estimate; starts: {loss:number;ok:boolean}[]; near:number;
  draws:number; converged:boolean; source?:string;
};
