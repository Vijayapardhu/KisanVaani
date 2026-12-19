export type VaaPhoto = {
  id: number
  taken_at: string
  latitude: number
  longitude: number
  accuracy_m: number | null
  source: string
  label: string
  confidence: number
}

export type VaaFlag = { code: string; detail: string }

export type ParcelCheck = {
  source:string
  result: "inside" | "ambiguous" | "outside" | "no_map"
  survey_no: string
  parcel_id: number | null
  area_acres: number | null
  distance_m: number | null
  geometry: { type: string; coordinates: unknown } | null
}

export type Boundary = {
  geojson: { type: string; coordinates: unknown } | null
  area_acres: number | null
  captured_at: string | null
  survey_no: string | null
  declared_acres: number | null
  difference_acres: number | null
  tolerance_acres: number | null
  within_tolerance: boolean | null
}

export type HistoryEvent = {
  at: string
  actor: string
  action: string
  reason: string | null
}

export type Weather = {
  days: number
  rain_mm: number | null
  max_c: number | null
  max_kmh: number | null
}

export type VaaDetail = {
  concerns:string[]
  satellite?:{result:string,before?:string,after?:string}
  id: string
  status: string
  vaa_state: string
  crop: string
  damage_type: string
  village: string
  loss_date: string
  deadline: string
  overdue: boolean
  farmer_name: string | null
  survey_no: string
  area_acres: number
  transcript: string | null
  farmer: {
    name: string | null
    phone: string | null
    village: string
    survey_no: string
    crop: string
  }
  photos: VaaPhoto[]
  flags: VaaFlag[]
  parcel_check: ParcelCheck
  history: HistoryEvent[]
  actions: string[]
  boundary: Boundary | null
  weather: Weather | null
  village_boundary: { type: string; coordinates: unknown } | null
}

export type BoundaryResult = Boundary

export type SubmitResult = "done" | "queued" | "error"
export type SubmitAction = (
  kind: string,
  payload: Record<string, unknown>,
) => Promise<SubmitResult>
