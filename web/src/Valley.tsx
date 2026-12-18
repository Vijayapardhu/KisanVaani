import React from "react"

function Palm({ x, y, scale, lean }: { x: number; y: number; scale: number; lean: number }) {
  return (
    <g transform={`translate(${x} ${y}) scale(${scale}) rotate(${lean})`}>
      <path d="M-7 0Q15 -136 0 -240L5 -240Q21 -122 7 0Z" fill="#513e28" />
      <g transform="translate(2 -238)" fill="#174937">
        {[-1, 1].map((side) => (
          <g key={side} transform={`scale(${side} 1)`}>
            {[-56, -30, 0, 28, 58].map((angle, i) => (
              <g key={angle} transform={`rotate(${angle + side * 6}) scale(${1 - i * 0.07} 1)`}>
                <path d="M0 0 Q63 -50 113 30 Q65 -9 0 0" />
                {Array.from({ length: 23 }, (_, j) => {
                  const u = j / 23,
                    x = 110 * u,
                    y = -75 * u * (1 - u) + 30 * u * u
                  return (
                    <path
                      key={j}
                      d={`M${x} ${y - 2} l7 2 q3 15 ${-7 + u * 20} ${18 + 8 * Math.sin(u * 3)}Z`}
                    />
                  )
                })}
              </g>
            ))}
          </g>
        ))}
      </g>
    </g>
  )
}

function Grain({ x, y, s, r }: { x: number; y: number; s: number; r: number }) {
  return (
    <g transform={`translate(${x} ${y}) scale(${s}) rotate(${r})`}>
      <path d="M0 0Q-12 -79 9 -168" stroke="#d4ae45" strokeWidth="2.4" fill="none" />
      <path
        d="M-4 -35Q-21 -81 -65 -101Q-21 -93 -4 -35M-3 -65Q16 -108 52 -121Q14 -96 -3 -65"
        fill="currentColor"
      />
      {Array.from({ length: 9 }, (_, i) => (
        <g key={i} transform={`translate(${2 + i * 0.9} ${-121 - i * 5.6})`}>
          <path
            d="M0 0Q-10 -5 -9 -15Q0 -9 0 0M0 2Q2 -9 13 -11Q10 -2 0 2"
            fill={i % 2 ? "#efb942" : "#fcd46a"}
          />
        </g>
      ))}
    </g>
  )
}

export function Valley() {
  return (
    <svg className="valley" aria-hidden="true" viewBox="0 0 800 660" preserveAspectRatio="none">
      <defs>
        <linearGradient id="sky" x2="0" y2="1">
          <stop stopColor="#f5efcf" />
          <stop offset=".38" stopColor="#ffdb8f" />
          <stop offset="1" stopColor="#ee9758" />
        </linearGradient>
        <linearGradient id="field" x2=".23" y2="1">
          <stop stopColor="#dfbc4e" />
          <stop offset=".55" stopColor="#97a83c" />
          <stop offset="1" stopColor="#17614a" />
        </linearGradient>
        <linearGradient id="front" x2="0" y2="1">
          <stop stopColor="#377545" />
          <stop offset="1" stopColor="#083e34" />
        </linearGradient>
        <filter id="paper">
          <feTurbulence
            type="fractalNoise"
            baseFrequency=".54"
            numOctaves="3"
            stitchTiles="stitch"
          />
        </filter>
        <g id="tree">
          <path d="M-4 3L0 -41L6 -46L3 3" fill="#53412a" />
          <circle cy="-54" r="29" />
          <circle cx="24" cy="-42" r="22" />
          <circle cx="-23" cy="-37" r="21" />
        </g>
      </defs>
      <path fill="url(#sky)" d="M0 0H800V660H0Z" />
      <circle cx="523" cy="184" r="121" fill="#ffeba4" opacity=".54" />
      <circle cx="523" cy="184" r="88" fill="#fff6ca" />
      <g fill="#fff7d6" opacity=".84">
        <path d="M84 153q27 -12 61 -9q45 -42 86 -2q30 -9 59 11Z" />
        <path d="M585 109q21 -9 33 -6q30 -23 59 0q23 -6 42 6Z" />
        <path d="M318 200q42 -15 87 -7l110 7Z" />
      </g>
      <g fill="none" stroke="#394f38" strokeWidth="3" strokeLinecap="round">
        <path d="M311 87q12 -4 20 8q6 -13 20 -13M360 53q8 -3 14 5q5 -8 13 -8M391 108q7 -3 15 6q6 -10 14 -9" />
      </g>
      <path fill="#e5aa63" d="M0 172 Q128 154 231 211T462 224Q584 214 673 161T800 170V380H0Z" />
      <path fill="#b4aa62" d="M0 188Q107 187 244 242T537 250Q726 169 800 212V403H0Z" />
      <path fill="#779259" d="M0 205Q74 195 230 272T512 279Q632 263 800 233V379H0Z" />
      <path fill="#447854" d="M0 247Q176 241 354 316Q540 336 800 256V410H0Z" />
      {Array.from({ length: 49 }, (_, i) => (
        <use
          key={i}
          href="#tree"
          fill={i % 3 ? "#32634a" : "#487748"}
          transform={`translate(${i * 17} ${337 + Math.sin(i / 9) * 15}) scale(${0.32 + ((i * 37) % 17) * 0.023})`}
        />
      ))}
      <path d="M0 333Q494 372 800 302V660H0" fill="url(#field)" />
      <path d="M0 342Q241 343 424 383Q583 413 800 341V410Q576 470 341 404T0 374" fill="#83a04d" />
      <path d="M0 363 Q198 334 397 395T800 367" fill="none" stroke="#ffda66" strokeWidth="9" />
      <Palm x={180} y={352} scale={0.9} lean={-12} />
      <Palm x={211} y={353} scale={0.65} lean={7} />
      <Palm x={641} y={334} scale={0.54} lean={7} />
      <use href="#tree" transform="translate(319 352) scale(.92)" fill="#1d5840" />
      <use href="#tree" transform="translate(67 355) scale(.89)" fill="#1c513a" />
      <g transform="translate(184 302)">
        <path fill="#fbe6aa" d="M0 15H77L99 -10L122 16V54H0Z" />
        <path fill="#d49449" d="M0 15H74V54H0Z" />
        <path fill="#9c3925" d="M-10 20L14 -12H98L75 20Z" />
        <path fill="none" stroke="#692f24" strokeWidth="6" d="M-9 20H75L98 -11L129 19" />
        <path fill="#413e2a" d="M89 26H107V54H89ZM13 27H26V41H13ZM43 27H56V41H43Z" />
      </g>
      <path fill="#bbce59" d="M0 377 Q300 349 433 424T800 400V660H0Z" />
      <path d="M800 385Q190 436 0 536V645Q192 492 800 399" fill="#557e3c" />
      <path d="M0 405Q152 371 395 418L0 487" fill="#dcba42" />
      {Array.from({ length: 11 }, (_, i) => (
        <path
          key={i}
          d={`M${i * 47 - 80} 553Q${i * 18 + 168} 445 800 ${388 + i * 5}`}
          stroke={i % 3 ? "#e4c64e" : "#849c35"}
          fill="none"
          strokeWidth={5 + i * 1.3}
        />
      ))}
      <path d="M497 356Q730 364 527 415T325 599H490Q277 509 554 428T497 356" fill="#fce4a0" />
      <path d="M0 551Q235 419 476 533T800 482V660H0" fill="url(#front)" />
      <path d="M800 460Q560 467 399 584T0 587V660H800" fill="#194f38" />
      {Array.from({ length: 54 }, (_, i) => (
        <Grain
          key={i}
          x={i * 16 - 25}
          y={670 + (i % 4) * 19}
          s={0.46 + Math.cos(i * 0.12) * 0.28 + ((i * 29) % 12) * 0.035}
          r={-42 + ((i * 31) % 70)}
        />
      ))}
      <path d="M0 600Q139 694 440 607T800 572V660H0" fill="#0d4536" opacity=".9" />
      {[0, 1, 2, 3, 4, 5].map((i) => (
        <Grain key={i} x={80 + i * 17} y={706} s={1.35 - i * 0.09} r={i * 15 - 31} />
      ))}
      {[0, 1, 2, 3, 4].map((i) => (
        <Grain key={i} x={680 + i * 25} y={705} s={0.92 + i * 0.13} r={i * 13 - 32} />
      ))}
      <path
        fill="#fff"
        filter="url(#paper)"
        opacity=".15"
        d="M0 0H800V660H0Z"
        style={{ mixBlendMode: "multiply" }}
      />
    </svg>
  )
}
