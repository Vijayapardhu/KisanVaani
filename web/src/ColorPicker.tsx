import React, { useCallback, useState } from "react"

/**
 * Reusable RGB color picker.
 * Shows a text input (#RRGGBB) plus R/G/B sliders and a swatch.
 * Calls onChange with a hex string when the color changes.
 */
export function ColorPicker({
  value,
  onChange,
  label = "Color",
}: {
  value: string
  onChange: (hex: string) => void
  label?: string
}) {
  const [rgb, setRgb] = useState(() => hexToRgb(value) ?? { r: 0, g: 0, b: 0 })

  const handleHex = (e: React.ChangeEvent<HTMLInputElement>) => {
    const hex = e.target.value.replace(/^#/, "")
    if (/^[0-9A-Fa-f]{6}$/.test(hex)) {
      const rgb = hexToRgb("#" + hex)
      if (rgb) setRgb(rgb)
      onChange("#" + hex.toUpperCase())
    }
  }

  const handleChannel = (key: "r" | "g" | "b") => (e: React.ChangeEvent<HTMLInputElement>) => {
    const v = Math.min(255, Math.max(0, parseInt(e.target.value, 10) || 0))
    setRgb((p) => ({ ...p, [key]: v }))
    onChange(rgbToHex({ ...rgb, [key]: v }))
  }

  return (
    <div className="colorPicker">
      <label className="colorPickerLabel">{label}</label>
      <div className="colorPickerRow">
        <input
          className="colorPickerHex"
          value={"#" + (value || "").replace(/^#/, "")}
          onChange={handleHex}
          maxLength={7}
        />
        <div className="colorPickerSwatch" style={{ backgroundColor: value }} />
      </div>
      <div className="colorPickerSliders">
        {(["r", "g", "b"] as const).map((key) => (
          <div key={key} className="colorPickerSliderRow">
            <span className="colorPickerSliderLabel">{key.toUpperCase()}</span>
            <input
              type="range"
              min="0"
              max="255"
              value={rgb[key]}
              onChange={handleChannel(key as "r" | "g" | "b")}
              className="colorPickerSlider"
            />
            <span className="colorPickerSliderValue">{rgb[key]}</span>
          </div>
        ))}
      </div>
    </div>
  )
}

function hexToRgb(hex: string) { const m = hex.match(/^#?([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i); if (!m) return null; return { r: parseInt(m[1], 16), g: parseInt(m[2], 16), b: parseInt(m[3], 16) } }
function rgbToHex({ r, g, b }: { r: number; g: number; b: number }) { return "#" + [r, g, b].map((v) => v.toString(16).padStart(2, "0")).join("").toUpperCase() }
