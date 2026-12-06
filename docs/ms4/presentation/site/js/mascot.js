// The ATLAS mascot from the app (src/frontend/src/components/Atlas.tsx), redrawn as plain SVG strings.
// States: calm (breathing), strain (trembling, traffic flowing, sweating), happy (cheer and sparkles),
// worried (sweat, cracked globe), shocked (cracked, sparking, wobbling). viewBox 0 0 200 258.
window.Mascot = (() => {
  let n = 0;
  const limb = d => `<path d="${d}" class="atl-ink" stroke-width="6.4" fill="none" stroke-linecap="round" stroke-linejoin="round"/>
    <path d="${d}" class="atl-paper-stroke" stroke-width="2.6" fill="none" stroke-linecap="round" stroke-linejoin="round"/>`;

  const BROWS = {
    calm: 'M91 159.5 Q94 158 97 159.5 M103 159.5 Q106 158 109 159.5',
    happy: 'M91 159 Q94 156.5 97 158.5 M103 158.5 Q106 156.5 109 159',
    strain: 'M91 158 L97 160.6 M103 160.6 L109 158',
    worried: 'M91 160.5 L97 158 M103 158 L109 160.5',
    shocked: 'M91 157.5 Q94 155.5 97 157.5 M103 157.5 Q106 155.5 109 157.5',
  };
  const MOUTH = {
    calm: '<path d="M96 173 Q100 175 104 173" class="atl-ink" stroke-width="1.5" fill="none" stroke-linecap="round"/>',
    happy: '<path d="M94.5 171.5 Q100 178.5 105.5 171.5 Q100 174 94.5 171.5 Z" class="atl-ink atl-fill-ink" stroke-width="1.3" stroke-linejoin="round"/>',
    strain: '<rect x="95" y="171.6" width="10" height="3.4" rx="1" class="atl-ink atl-paper" stroke-width="1.3"/><path d="M97.5 171.6 v3.4 M100 171.6 v3.4 M102.5 171.6 v3.4" class="atl-ink" stroke-width="0.8"/>',
    worried: '<path d="M95 174.5 Q97.5 172 100 174.5 Q102.5 177 105 174.5" class="atl-ink" stroke-width="1.5" fill="none" stroke-linecap="round"/>',
    shocked: '<ellipse cx="100" cy="174" rx="2.4" ry="3" class="atl-ink atl-fill-ink" stroke-width="1"/>',
  };
  function face(mood) {
    const eyes = mood === 'strain'
      ? '<path d="M92.5 164 L96.5 165.5 L92.5 167 M107.5 164 L103.5 165.5 L107.5 167" class="atl-ink" stroke-width="1.5" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
      : `<ellipse cx="95" cy="165.2" rx="${mood === 'shocked' ? 2.3 : 1.7}" ry="${mood === 'shocked' ? 2.6 : 2.1}" class="atl-fill-ink"/>
         <ellipse cx="105" cy="165.2" rx="${mood === 'shocked' ? 2.3 : 1.7}" ry="${mood === 'shocked' ? 2.6 : 2.1}" class="atl-fill-ink"/>
         <circle cx="95.6" cy="164.4" r="0.55" class="atl-fill-paper"/><circle cx="105.6" cy="164.4" r="0.55" class="atl-fill-paper"/>`;
    return `<path d="${BROWS[mood]}" class="atl-ink" stroke-width="1.5" fill="none" stroke-linecap="round"/>
      <g class="atl-blink" style="transform-origin:100px 165px">${eyes}</g>${MOUTH[mood]}`;
  }

  const CONTINENTS = `<g class="atl-ink" stroke-width="1.3" fill="none" stroke-linejoin="round" stroke-linecap="round">
    <path d="M38 48 L44 38 L52 34 L60 30 L70 29 L78 31 L84 30 L88 34 L84 38 L86 42 L80 44 L78 50 L72 52 L70 58 L64 60 L60 66 L56 64 L54 58 L48 56 L44 52 Z"/>
    <path d="M60 66 L63 69 L66 72"/><path d="M86 24 L92 21 L98 23 L96 28 L90 30 Z"/>
    <path d="M66 72 L72 70 L78 72 L84 77 L83 84 L79 90 L76 98 L72 106 L70 114 L67 110 L66 100 L64 92 L62 84 L63 77 Z"/>
    <path d="M108 36 L112 31 L118 30 L121 33 L126 32 L128 36 L124 39 L120 42 L114 43 L110 41 Z"/>
    <path d="M108 50 L114 47 L122 48 L128 50 L133 54 L136 60 L134 68 L130 76 L126 84 L122 92 L119 94 L117 88 L115 80 L112 72 L110 66 L106 60 L106 54 Z"/>
    <path d="M128 31 L134 26 L142 24 L150 26 L158 30 L162 36 L160 42 L156 46 L150 48 L146 54 L140 52 L136 48 L132 44 L128 40 Z"/>
    <path d="M140 52 L144 58 L142 62 L139 57"/><path d="M140 96 L148 93 L155 96 L156 102 L150 106 L143 105 L140 101 Z"/>
    <path d="M40 76 Q100 86 160 76" stroke-dasharray="1 5" opacity="0.5"/></g>`;
  const NODES = { s1: [60, 42], s2: [100, 22], s3: [131, 50], s4: [84, 100], s5: [148, 84], c1: [48, 80], c2: [118, 78], c3: [88, 60], k1: [108, 46], k2: [122, 116] };
  const LINKS = [['s1', 'c3'], ['c3', 'k1'], ['k1', 's2'], ['k1', 's3'], ['s3', 's5'], ['c3', 's4'], ['s4', 'k2'], ['k2', 's5'], ['c1', 's1'], ['c1', 's4'], ['c2', 's3'], ['c2', 'k2'], ['s2', 's1']];
  const server = ([x, y], i) => `<g transform="translate(${x - 6} ${y - 8})"><rect width="12" height="16" rx="1.2" class="atl-ink atl-paper" stroke-width="1.4"/>
    <path d="M1.5 5.3 H10.5 M1.5 10.6 H10.5" class="atl-ink" stroke-width="1"/>
    ${[2.7, 8, 13.3].map((ly, j) => `<circle cx="9" cy="${ly}" r="1" class="atl-led" style="animation-delay:${(i * 0.23 + j * 0.11).toFixed(2)}s"/>`).join('')}
    <path d="M2.3 2.7 H6 M2.3 8 H6 M2.3 13.3 H6" class="atl-ink" stroke-width="0.9" stroke-linecap="round"/></g>`;
  const cube = ([x, y]) => `<g transform="translate(${x} ${y})" class="atl-ink" stroke-width="1.3" stroke-linejoin="round"><path d="M0 -6 L6 -3 L6 4 L0 7 L-6 4 L-6 -3 Z" class="atl-paper"/><path d="M-6 -3 L0 0 L6 -3 M0 0 V7" fill="none"/></g>`;
  const cloud = ([x, y]) => `<path transform="translate(${x - 11} ${y - 6})" d="M4 12 C0 12 0 7 4 6.5 C4.5 2 10 1 12 4.5 C14 2.5 18.5 3.5 18 7 C22 7 22.5 12 18.5 12 Z" class="atl-ink atl-paper" stroke-width="1.3" stroke-linejoin="round"/>`;
  const NETWORK = `<g class="atl-links">${LINKS.map(([a, b]) => `<line x1="${NODES[a][0]}" y1="${NODES[a][1]}" x2="${NODES[b][0]}" y2="${NODES[b][1]}"/>`).join('')}</g>
    ${['s1', 's2', 's3', 's4', 's5'].map((k, i) => server(NODES[k], i)).join('')}${['c1', 'c2', 'c3'].map(k => cube(NODES[k])).join('')}${['k1', 'k2'].map(k => cloud(NODES[k])).join('')}`;
  const sparkle = (x, y, d) => `<path d="M${x} ${y - 6} L${x + 1.6} ${y - 1.6} L${x + 6} ${y} L${x + 1.6} ${y + 1.6} L${x} ${y + 6} L${x - 1.6} ${y + 1.6} L${x - 6} ${y} L${x - 1.6} ${y - 1.6} Z" class="atl-sparkle" style="animation-delay:${d}s;transform-origin:${x}px ${y}px"/>`;

  const STATE = {
    calm: { mood: 'calm', cls: 'atl-breathe', status: '#5E6370' },
    strain: { mood: 'strain', cls: 'atl-tremble-hard atl-flow', status: '#1C8F52', sweat: true, effort: true },
    happy: { mood: 'happy', cls: 'atl-cheer atl-breathe', status: '#1C8F52', sparkles: true },
    worried: { mood: 'worried', cls: 'atl-tremble atl-flow', status: '#B86E00', sweat: true, cracked: true },
    shocked: { mood: 'shocked', cls: 'atl-wobble', status: '#D2372C', sweat: true, cracked: true, sparking: true },
  };

  function svg(state = 'calm') {
    const s = STATE[state], id = `atl${++n}`;
    return `<svg viewBox="0 0 200 258" class="atl ${s.cls}" style="--atl-status:${s.status};overflow:visible" role="img" aria-label="ATLAS mascot, ${state}">
      <defs>
        <clipPath id="${id}-globe"><circle cx="100" cy="76" r="62"/></clipPath>
        <filter id="${id}-boil" x="-10%" y="-10%" width="120%" height="120%"><feTurbulence type="fractalNoise" baseFrequency="0.03" numOctaves="2" seed="3"/><feDisplacementMap in="SourceGraphic" scale="1.8"/></filter>
        <pattern id="${id}-hatch" width="3" height="3" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="3" class="atl-ink" stroke-width="1"/></pattern>
      </defs>
      <g filter="url(#${id}-boil)">
        <g class="atl-rock">
          <path d="M44 254 C42 245 50 238 62 236 C77 233 92 236 106 235 C123 233 141 234 151 240 C158 244 158 250 156 254 Z" class="atl-ink atl-paper" stroke-width="2.4" stroke-linejoin="round"/>
          <path d="M70 242 L76 247 L74 252 M118 240 L112 246 L117 251 M136 243 L141 249 M92 246 L98 251" class="atl-ink" stroke-width="1.2" fill="none" stroke-linecap="round"/>
          <path d="M36 254 L40 247 M40 254 L44 249 M160 254 L163 248 M164 254 L168 249" class="atl-ink" stroke-width="1.3" stroke-linecap="round"/>
        </g>
        <g class="atl-body">
          ${limb('M91 219 L80 236 L61 237')}${limb('M109 219 L126 222 L130 238')}
          <path d="M55 233 C55 238 60 240 66 239 L66 235 Z" class="atl-ink atl-fill-ink" stroke-width="1"/>
          <path d="M127 236 L139 237 C141 240 138 242 133 242 L127 241 Z" class="atl-ink atl-fill-ink" stroke-width="1"/>
          <path d="M86 209 Q100 212 114 209 L117 221 L103 222 L100 216 L97 222 L83 221 Z" class="atl-ink" fill="url(#${id}-hatch)" stroke-width="2" stroke-linejoin="round"/>
          <path d="M89 183 Q100 188 111 183 L114 209 Q100 212 86 209 Z" class="atl-ink atl-paper" stroke-width="2.2" stroke-linejoin="round"/>
          <path d="M92 183 L93 188 M108 183 L107 188" class="atl-ink" stroke-width="1.2" stroke-linecap="round"/>
          <text x="100" y="202" text-anchor="middle" class="atl-ink-text">SAYJJ</text>
          <g class="atl-arms">
            ${limb('M90 185 L76 160 L65 131')}${limb('M110 185 L124 160 L135 131')}
            <ellipse cx="64" cy="129" rx="5" ry="4" transform="rotate(-30 64 129)" class="atl-ink atl-paper" stroke-width="2"/>
            <ellipse cx="136" cy="129" rx="5" ry="4" transform="rotate(30 136 129)" class="atl-ink atl-paper" stroke-width="2"/>
            ${s.effort ? '<g class="atl-effort" stroke-linecap="round"><path d="M62 152 q-3 3 0 6 M58 150 q-3 4 0 8" class="atl-ink" stroke-width="1.3" fill="none"/><path d="M138 152 q3 3 0 6 M142 150 q3 4 0 8" class="atl-ink" stroke-width="1.3" fill="none"/></g>' : ''}
          </g>
          <g class="atl-head">
            <path d="M87 158 C77 157 69 167 72 179 C74 187 68 192 61 194 C70 197 80 192 82 184 C84 176 86 169 91 164" class="atl-ink atl-fill-ink" stroke-width="2" stroke-linejoin="round"/>
            <circle cx="100" cy="166" r="14.5" class="atl-ink atl-paper" stroke-width="2.3"/>
            <path d="M86.5 163 C88 153 96 150.5 103 151 C110 151.5 114 156 114.5 161 C108 157 98 156.5 86.5 163 Z" class="atl-ink atl-fill-ink" stroke-width="1"/>
            ${face(s.mood)}
            ${s.sweat ? '<g class="atl-sweat"><path d="M116 157 c-2 3 -2 5 0 5.5 c2 -0.5 2 -2.5 0 -5.5 Z" class="atl-ink atl-water" stroke-width="0.9"/><path d="M83 168 c-1.6 2.4 -1.6 4 0 4.4 c1.6 -0.4 1.6 -2 0 -4.4 Z" class="atl-ink atl-water" stroke-width="0.9" style="animation-delay:.45s"/></g>' : ''}
          </g>
        </g>
        <g class="atl-globe">
          <circle cx="100" cy="76" r="64" class="atl-ink atl-paper" stroke-width="2.6"/>
          <g clip-path="url(#${id}-globe)">${CONTINENTS}${NETWORK}</g>
          ${s.cracked ? `<g class="atl-crack"><path d="M165.5 66 L155 71 L160 75 L149 82 L155 85 L145 93 L152.5 84.5 L147.5 81.5 L157 76.5 L152.5 72.5 L164.5 69.5 Z" class="atl-ink atl-fill-ink" stroke-width="1.2" stroke-linejoin="round"/>
            <path d="M155 85 L158 90 M149 82 L144 80 M160 75 L163 78" class="atl-ink" stroke-width="1.3" fill="none" stroke-linecap="round"/>
            ${s.sparking ? '<g class="atl-spark" stroke-linecap="round"><path d="M170 62 L178 56 M171 71 L181 71 M169 80 L177 86" class="atl-ink-status" stroke-width="2" fill="none"/><path d="M184 40 L183 54" class="atl-ink" stroke-width="2.6" stroke-linecap="round"/><circle cx="182.6" cy="59" r="1.5" class="atl-fill-ink"/></g>' : ''}</g>` : ''}
          ${s.sparkles ? `<g class="atl-sparkles">${sparkle(36, 22, 0)}${sparkle(168, 30, 0.12)}${sparkle(176, 108, 0.24)}${sparkle(26, 100, 0.18)}</g>` : ''}
        </g>
      </g>
    </svg>`;
  }
  return { svg };
})();
