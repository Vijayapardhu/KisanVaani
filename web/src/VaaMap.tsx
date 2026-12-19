import React from "react"
import { useTranslation } from "react-i18next"

export type GeoPolygon = {
  type: string
  coordinates: unknown
}

export type MapPhoto = {
  id: number
  latitude: number
  longitude: number
  accuracy_m: number | null
}

type Props = {
  village?: GeoPolygon | null
  parcel?: GeoPolygon | null
  recorded?: GeoPolygon | null
  photos: MapPhoto[]
  compact?: boolean
}

type XY = { x: number; y: number }

function ringsOf(geometry: GeoPolygon | null | undefined): number[][][] {
  if (!geometry || geometry.type !== "Polygon") return []
  const rings = geometry.coordinates
  if (!Array.isArray(rings)) return []
  return rings.filter(
    (ring): ring is number[][] =>
      Array.isArray(ring) &&
      ring.every(
        (pair) =>
          Array.isArray(pair) &&
          pair.length >= 2 &&
          Number.isFinite(pair[0]) &&
          Number.isFinite(pair[1]),
      ),
  )
}

function project(points: { lat: number; lon: number }[]) {
  const lat0 =
    points.reduce((sum, point) => sum + point.lat, 0) / Math.max(points.length, 1)
  const lon0 =
    points.reduce((sum, point) => sum + point.lon, 0) / Math.max(points.length, 1)
  const cos = Math.max(0.05, Math.cos((lat0 * Math.PI) / 180))
  const metres = points.map((point) => ({
    x: (point.lon - lon0) * cos * 111_320,
    y: (point.lat - lat0) * 111_320,
  }))
  const xs = metres.map((point) => point.x)
  const ys = metres.map((point) => point.y)
  const minX = Math.min(...xs)
  const maxX = Math.max(...xs)
  const minY = Math.min(...ys)
  const maxY = Math.max(...ys)
  const width = 360
  const height = 250
  const pad = 26
  const spanX = Math.max(maxX - minX, 20)
  const spanY = Math.max(maxY - minY, 20)
  const scale = Math.min((width - pad * 2) / spanX, (height - pad * 2) / spanY)
  const offsetX = (width - spanX * scale) / 2
  const offsetY = (height - spanY * scale) / 2
  return {
    scale,
    map(point: { x: number; y: number }): XY {
      return {
        x: offsetX + (point.x - minX) * scale,
        y: height - offsetY - (point.y - minY) * scale,
      }
    },
  }
}

function MapView({ village, parcel, recorded, photos, compact }: Props) {
  const { t } = useTranslation()
  const polygonSets = {
    village: ringsOf(village),
    parcel: ringsOf(parcel),
    recorded: ringsOf(recorded),
  }
  const polygonPoints: { lat: number; lon: number }[] = []
  for (const rings of Object.values(polygonSets)) {
    for (const ring of rings) {
      for (const pair of ring) {
        polygonPoints.push({ lon: pair[0], lat: pair[1] })
      }
    }
  }
  const all = [
    ...polygonPoints,
    ...photos.map((photo) => ({ lat: photo.latitude, lon: photo.longitude })),
  ]
  if (!all.length)
    return <p className="vaaEmpty">{t("noMapData")}</p>
  const projection = project(all)
  const lat0 =
    all.reduce((sum, point) => sum + point.lat, 0) / all.length
  const lon0 =
    all.reduce((sum, point) => sum + point.lon, 0) / all.length
  const cos = Math.max(0.05, Math.cos((lat0 * Math.PI) / 180))
  const mapOrigin = (lat: number, lon: number) =>
    projection.map({
      x: (lon - lon0) * cos * 111_320,
      y: (lat - lat0) * 111_320,
    })
  const pathForRings = (rings: number[][][]) =>
    rings
      .map(
        (ring) =>
          ring
            .map((pair, index) => {
              const p = mapOrigin(pair[1], pair[0])
              return (index ? "L" : "M") + p.x.toFixed(1) + " " + p.y.toFixed(1)
            })
            .join(" ") + " Z",
      )
      .join(" ")
  const villagePath = pathForRings(polygonSets.village)
  const parcelPath = pathForRings(polygonSets.parcel)
  const recordedPath = pathForRings(polygonSets.recorded)
  return (
    <div className={"vaaMap" + (compact ? " compact" : "")}>
      <svg viewBox="0 0 360 250" role="img" aria-label={t("photosMap")}>
        <rect x="0" y="0" width="360" height="250" rx="12" fill="#eef4ec" />
        {villagePath && (
          <path
            d={villagePath}
            fill="#cfe3d5"
            fillOpacity="0.35"
            stroke="#2e6f54"
            strokeWidth="2"
            strokeDasharray="7 4"
          />
        )}
        {parcelPath && (
          <path
            d={parcelPath}
            fill="#f3cf7a"
            fillOpacity="0.35"
            stroke="#a86a0c"
            strokeWidth="2"
          />
        )}
        {recordedPath && (
          <path
            d={recordedPath}
            fill="none"
            stroke="#0c4f8a"
            strokeWidth="2.4"
            strokeDasharray="3 3"
          />
        )}
        {photos.map((photo, index) => {
          const p = mapOrigin(photo.latitude, photo.longitude)
          const radius = Math.max(
            4,
            Math.min(40, (photo.accuracy_m || 0) * projection.scale),
          )
          return (
            <g key={photo.id}>
              {photo.accuracy_m != null && (
                <circle
                  cx={p.x}
                  cy={p.y}
                  r={radius}
                  fill="#b8452e"
                  fillOpacity="0.14"
                  stroke="#b8452e"
                  strokeOpacity="0.45"
                />
              )}
              <circle cx={p.x} cy={p.y} r="5.5" fill="#b8452e" stroke="#fff" strokeWidth="1.5" />
              <text x={p.x + 8} y={p.y - 7} fontSize="11" fill="#5e2115" fontWeight="700">
                {index + 1}
              </text>
            </g>
          )
        })}
      </svg>
      <div className="vaaMapLegend">
        {villagePath && <span><i className="lgVillage" />{t("villageBoundary")}</span>}
        {parcelPath && <span><i className="lgParcel" />{t("parcelPolygon")}</span>}
        {recordedPath && <span><i className="lgRecorded" />{t("recordedBoundary")}</span>}
        {photos.length > 0 && <span><i className="lgPhoto" />{t("photoPoints")}</span>}
      </div>
    </div>
  )
}

export function VaaMap(props: Props) {
  return <MapView {...props} />
}
