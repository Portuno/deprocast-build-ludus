"""Retratos embebidos (SVG). Se sirven en /retratos/<clave>.svg.

joaquin_galturn: retrato de Corruptópolis (src/galturn.js), el mismo personaje.
"""

PORTRAITS: dict[str, str] = {
    "joaquin_galturn": r'''<svg viewBox="0 0 160 220" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Joaquín K. Galturn">
  <defs>
    <linearGradient id="galShade" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#05070d" stop-opacity=".92"/><stop offset=".55" stop-color="#05070d" stop-opacity=".35"/><stop offset="1" stop-color="#05070d" stop-opacity="0"/></linearGradient>
    <linearGradient id="galCoat" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#0d1222"/><stop offset=".7" stop-color="#18203a"/><stop offset="1" stop-color="#2a2a3a"/></linearGradient>
    <clipPath id="galFace"><ellipse cx="80" cy="104" rx="25" ry="31"/></clipPath>
  </defs>
  <g>
    <path d="M6 220 Q14 156 80 146 Q146 156 154 220 Z" fill="url(#galCoat)"/>
    <path d="M146 220 Q142 166 104 152" fill="none" stroke="#ffb547" stroke-width="2" opacity=".75"/>
    <path d="M80 148 L80 220" stroke="#05070d" stroke-width="2" opacity=".6"/>
    <circle cx="112" cy="186" r="9" fill="#ff6fb0"/><text x="112" y="190.5" text-anchor="middle" font-family="Chakra Petch,sans-serif" font-weight="700" font-size="12" fill="#0c1020">K</text>
    <ellipse cx="80" cy="104" rx="25" ry="31" fill="#c9a07c"/>
    <g clip-path="url(#galFace)"><rect x="40" y="60" width="80" height="80" fill="url(#galShade)"/><path d="M98 80 L110 80 L110 140 L100 140 Z" fill="#ffb547" opacity=".16"/></g>
    <g><circle cx="69" cy="101" r="8.5" fill="#05070d" stroke="#2c3350" stroke-width="1.5"/><circle cx="91" cy="101" r="8.5" fill="#05070d" stroke="#2c3350" stroke-width="1.5"/><path d="M77.5 101 L82.5 101" stroke="#2c3350" stroke-width="2"/>
      <rect x="86" y="96" width="5" height="2" rx="1" fill="#ffe3b0" transform="rotate(-30 88 97)"/></g>
    <path d="M40 158 L78 116 L76 178 Z" fill="#141a30" stroke="#2c3350" stroke-width="1.5"/>
    <path d="M120 158 L82 116 L84 178 Z" fill="#1a2140" stroke="#ffb547" stroke-width="1.5" stroke-opacity=".6"/>
    <ellipse cx="80" cy="76" rx="60" ry="12" fill="#0b0f1c" stroke="#ffb547" stroke-width="1.5" stroke-opacity=".5"/>
    <path d="M45 76 Q45 36 80 34 Q115 36 115 76 Z" fill="#11162a"/>
    <path d="M80 36 Q78 52 80 60" stroke="#05070d" stroke-width="3" fill="none" opacity=".7"/>
    <rect x="46" y="64" width="68" height="8" fill="#ffb547"/>
    <path d="M114 40 Q118 56 115 76" fill="none" stroke="#ffb547" stroke-width="1.5" opacity=".55"/>
  </g>
  
</svg>''',
}
