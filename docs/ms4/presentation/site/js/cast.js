// The cast, drawn from everyone's photos: Wimpy-Kid stick figures with oversized heads (viewBox 0 0 200 310).
// Gradients, patterns and the pen-wobble filter they reference live in index.html (#cast-defs).
window.Cast = (() => {
const INK = '#23262D';

// ---------- shared pieces ----------
const legs = (pants = null) => `
  ${pants ? `<path d="M80 226 L120 226 L122 262 L104 262 L100 240 L96 262 L78 262 Z" fill="${pants}" class="ink"/>` : ''}
  <path class="ink" d="M90 ${pants ? 262 : 226} L87 300"/><path class="ink" d="M110 ${pants ? 262 : 226} L113 300"/>
  <path class="ink" d="M87 300 Q78 299 74 303"/><path class="ink" d="M113 300 Q122 299 126 303"/>`;

const arms = (sleeve = null) => sleeve
  ? `<path d="M78 166 Q62 190 58 222 L68 224 Q72 196 84 180 Z" fill="${sleeve}" class="ink"/>
     <path d="M122 166 Q138 190 142 222 L132 224 Q128 196 116 180 Z" fill="${sleeve}" class="ink"/>
     <circle cx="62" cy="228" r="5" fill="#fff" class="ink"/><circle cx="138" cy="228" r="5" fill="#fff" class="ink"/>`
  : `<path class="ink" d="M80 168 Q64 194 62 224"/><path class="ink" d="M120 168 Q136 194 138 224"/>
     <circle cx="62" cy="228" r="4.5" fill="#fff" class="ink"/><circle cx="138" cy="228" r="4.5" fill="#fff" class="ink"/>`;

const tee = (fill = '#fff', label = 'SAYJJ') => `
  <path d="M78 160 Q100 154 122 160 L127 230 L73 230 Z" fill="${fill}" class="ink"/>
  ${label ? `<text x="100" y="200" text-anchor="middle" font-family="Kalam" font-weight="700" font-size="15" fill="${INK}">${label}</text>` : ''}`;

const head = (cx = 100, cy = 98, r = 52) => `<circle cx="${cx}" cy="${cy}" r="${r}" fill="#fff" class="ink"/>`;
const eyes = (y = 98, dx = 16) => `<circle cx="${100 - dx}" cy="${y}" r="3.4" fill="${INK}"/><circle cx="${100 + dx}" cy="${y}" r="3.4" fill="${INK}"/>`;
const smile = (y = 120) => `<path class="ink" d="M86 ${y} Q100 ${y + 11} 114 ${y}"/>`;
const svg = (inner, label) => `<svg viewBox="0 0 200 310" role="img" aria-label="${label}"><g filter="url(#rough)">${inner}</g></svg>`;

// ---------- Pavlos ----------
// kicking stance: one leg planted, the other in its own group (.kick-leg) that swings from the hip at (110, 240)
const KICK_LEGS = (pants) => `
  <path d="M80 226 L120 226 L119 242 L81 242 Z" fill="${pants}" class="ink"/>
  <path d="M81 240 L99 240 L97 262 L79 262 Z" fill="${pants}" class="ink"/>
  <path class="ink" d="M88 262 L86 300"/><path class="ink" d="M86 300 Q77 299 73 303"/>
  <g class="kick-leg">
    <path d="M101 238 L119 238 L118 262 L102 262 Z" fill="${pants}" class="ink"/>
    <path class="ink" d="M110 262 L111 298"/><path d="M106 296 Q124 294 132 302 L106 304 Z" fill="#23262D" class="ink"/>
  </g>`;
function pavlos({ angry = false, kick = false, joy = false } = {}) {
  const skin = angry ? '#F4A6A0' : '#fff';
  return `
  ${kick ? KICK_LEGS('#2E3140') : legs('#2E3140')}
  <!-- leather jacket over a dark shirt -->
  <path d="M76 160 Q100 152 124 160 L130 232 L70 232 Z" fill="#3A3C42" class="ink"/>
  <path d="M92 158 L100 206 L108 158 Z" fill="#1F2433" stroke="${INK}" stroke-width="2"/>
  <path class="ink" d="M92 158 L86 176 L95 180" stroke-width="2.4"/><path class="ink" d="M108 158 L114 176 L105 180" stroke-width="2.4"/>
  <circle cx="100" cy="186" r="1.6" fill="#8D94A6"/><circle cx="100" cy="198" r="1.6" fill="#8D94A6"/>
  <path d="M90 170 L90 230" stroke="#8C8E94" stroke-width="1.4" stroke-dasharray="2 2.5"/>
  <path d="M110 170 L110 230" stroke="#8C8E94" stroke-width="1.4" stroke-dasharray="2 2.5"/>
  ${arms('#3A3C42')}
  <!-- big ears -->
  <path d="M50 86 Q32 80 31 100 Q32 122 52 118" fill="${skin}" class="ink"/>
  <path d="M150 86 Q168 80 169 100 Q168 122 148 118" fill="${skin}" class="ink"/>
  <path class="ink" d="M42 94 Q38 102 44 110" stroke-width="2"/><path class="ink" d="M158 94 Q162 102 156 110" stroke-width="2"/>
  <!-- bald dome, wide jaw -->
  <path d="M50 102 Q46 26 100 24 Q154 26 150 102 Q150 156 100 164 Q50 156 50 102 Z" fill="${skin}" class="ink"/>
  <!-- short grey hair at the temples -->
  <g stroke="#7C8089" stroke-width="2" stroke-linecap="round">
    <path d="M54 70 l3 7"/><path d="M53 78 l3 7"/><path d="M54 86 l3 6"/><path d="M58 64 l3 7"/>
    <path d="M146 70 l-3 7"/><path d="M147 78 l-3 7"/><path d="M146 86 l-3 6"/><path d="M142 64 l-3 7"/>
  </g>
  <!-- glasses pushed up on top of the head -->
  <path class="ink" d="M62 50 Q54 58 52 74" stroke-width="2.6"/><path class="ink" d="M138 50 Q146 58 148 74" stroke-width="2.6"/>
  <rect x="61" y="36" width="34" height="17" rx="5" fill="rgba(160,190,215,0.35)" stroke="${INK}" stroke-width="4"/>
  <rect x="105" y="36" width="34" height="17" rx="5" fill="rgba(160,190,215,0.35)" stroke="${INK}" stroke-width="4"/>
  <path class="ink" d="M95 43 Q100 39 105 43" stroke-width="3.4"/>
  <!-- stubble beard -->
  <path d="M58 116 Q60 154 100 164 Q140 154 142 116 Q134 128 122 128 Q100 122 78 128 Q66 128 58 116 Z" fill="url(#stubble)" stroke="none"/>
  <path d="M82 124 Q100 117 118 124" stroke="#6F7279" stroke-width="5" stroke-linecap="round" fill="none"/>
  ${joy ? `
    <!-- happy crying: brows up, eyes squeezed shut, mouth wide open, tears running -->
    <path class="ink" d="M72 78 Q82 70 92 77" stroke-width="2.6"/><path class="ink" d="M108 77 Q118 70 128 78" stroke-width="2.6"/>
    <path class="ink" d="M75 98 Q84 88 93 98" stroke-width="3"/><path class="ink" d="M107 98 Q116 88 125 98" stroke-width="3"/>
    <ellipse cx="68" cy="114" rx="9" ry="5" fill="#F4A6A0" opacity=".6"/><ellipse cx="132" cy="114" rx="9" ry="5" fill="#F4A6A0" opacity=".6"/>
    <path d="M78 125 Q100 160 122 125 Z" fill="#8E3B3B" class="ink" stroke-width="2.8"/>
    <path d="M82 127 L118 127 L116 133 L84 133 Z" fill="#fff"/>
    <path d="M76 100 Q69 120 73 146" stroke="#7FB6E8" stroke-width="5" stroke-linecap="round" fill="none"/>
    <path d="M124 100 Q131 120 127 146" stroke="#7FB6E8" stroke-width="5" stroke-linecap="round" fill="none"/>
    <g fill="#7FB6E8" stroke="${INK}" stroke-width="1.4">
      <path class="tear-drop" d="M73 146 Q66 156 73 161 Q80 156 73 146 Z"/>
      <path class="tear-drop late" d="M127 146 Q120 156 127 161 Q134 156 127 146 Z"/>
    </g>`
  : angry ? `
    <path class="ink" d="M72 80 L92 88"/><path class="ink" d="M128 80 L108 88"/>
    <circle cx="84" cy="96" r="3.6" fill="${INK}"/><circle cx="116" cy="96" r="3.6" fill="${INK}"/>
    <path d="M84 138 L116 138 L116 146 L84 146 Z" fill="#fff" class="ink" stroke-width="2.4"/>
    <path d="M92 138 V146 M100 138 V146 M108 138 V146" stroke="${INK}" stroke-width="1.6"/>
    <g class="ink" stroke="#9AA0AA" stroke-width="2.6">
      <path d="M38 40 q-8 -8 0 -16 q8 -8 0 -16"/><path d="M162 40 q8 -8 0 -16 q-8 -8 0 -16"/>
    </g>`
  : `
    <path class="ink" d="M74 84 Q84 78 93 83" stroke-width="2.6"/><path class="ink" d="M107 83 Q116 78 126 84" stroke-width="2.6"/>
    <circle cx="84" cy="96" r="3.6" fill="${INK}"/><circle cx="116" cy="96" r="3.6" fill="${INK}"/>
    <path d="M82 131 Q100 152 118 131 Q100 136 82 131 Z" fill="#fff" class="ink" stroke-width="2.8"/>
    <path d="M85 134 Q100 139 115 134" stroke="${INK}" stroke-width="1.3" fill="none"/>`}
  <!-- long nose -->
  <path class="ink" d="M100 98 Q104 112 107 117 Q103 121 96 119" stroke-width="2.4"/>`;
}

// ---------- Alyssa ----------
function alyssa() {
  return `
  <!-- long hair behind, brown roots to blonde ends -->
  <path d="M44 104 Q38 30 100 28 Q162 30 156 104 L162 246 Q146 258 130 246 L124 160 L76 160 L70 246 Q54 258 38 246 Z" fill="url(#alyssaHair)" class="ink"/>
  ${legs('#23262D')}
  <!-- black long-sleeve top -->
  <path d="M78 158 Q100 152 122 158 L126 230 L74 230 Z" fill="#23262D" class="ink"/>
  ${arms('#23262D')}
  <!-- fine gold necklace -->
  <path d="M88 160 Q100 178 112 160" fill="none" stroke="#D4AE3A" stroke-width="1.6"/>
  <circle cx="100" cy="174" r="2.4" fill="#D4AE3A"/>
  <!-- face -->
  <ellipse cx="100" cy="100" rx="45" ry="52" fill="#fff" class="ink"/>
  <!-- centre parting, hair framing the face -->
  <path d="M54 112 Q50 48 100 42 Q150 48 146 112 Q142 72 104 56 L100 50 L96 56 Q58 72 54 112 Z" fill="url(#alyssaHair)" class="ink" stroke-width="2.4"/>
  <!-- front locks over the shoulders -->
<path d="M54 104 Q48 130 56 154 L66 152 Q60 130 63 108 Z" fill="url(#alyssaHair)" class="ink" stroke-width="2.4"/>
      <path d="M146 104 Q152 130 144 154 L134 152 Q140 130 137 108 Z" fill="url(#alyssaHair)" class="ink" stroke-width="2.4"/>
  <!-- earrings -->
  <circle cx="58" cy="122" r="3" fill="#D4AE3A" stroke="${INK}" stroke-width="1.2"/>
  <circle cx="142" cy="122" r="3" fill="#D4AE3A" stroke="${INK}" stroke-width="1.2"/>
  <!-- light brows, smiling eyes, big smile -->
  <path class="ink" d="M76 86 Q84 82 92 85" stroke-width="2" stroke="#8A6A44"/><path class="ink" d="M108 85 Q116 82 124 86" stroke-width="2" stroke="#8A6A44"/>
  <circle cx="84" cy="98" r="3.6" fill="${INK}"/><circle cx="116" cy="98" r="3.6" fill="${INK}"/>
  <path class="ink" d="M78 104 Q84 107 90 104" stroke-width="1.4"/><path class="ink" d="M110 104 Q116 107 122 104" stroke-width="1.4"/>
  <path class="ink" d="M100 102 Q102 110 98 113" stroke-width="2"/>
  <path d="M80 120 Q100 144 120 120 Q100 127 80 120 Z" fill="#fff" class="ink" stroke-width="2.6"/>
  <path d="M84 123 Q100 128 116 123" stroke="${INK}" stroke-width="1.2" fill="none"/>`;
}

// ---------- people from photos: shared builder ----------
const HANDS = `<circle cx="62" cy="228" r="4.5" fill="#fff" class="ink"/><circle cx="138" cy="228" r="4.5" fill="#fff" class="ink"/>`;
const EARS = `<path d="M51 94 Q39 92 40 105 Q42 117 53 114" fill="#fff" class="ink"/><path d="M149 94 Q161 92 160 105 Q158 117 147 114" fill="#fff" class="ink"/>`;
const torso = (c, neck = '') => `<path d="M76 160 Q100 154 124 160 L128 230 L72 230 Z" fill="${c}" class="ink"/>${neck}`;
const shortSleeves = (c) => `
  <path d="M77 161 L62 184 L72 190 L81 176 Z" fill="${c}" class="ink"/>
  <path d="M123 161 L138 184 L128 190 L119 176 Z" fill="${c}" class="ink"/>
  <path class="ink" d="M67 188 Q63 206 62 224"/><path class="ink" d="M133 188 Q137 206 138 224"/>${HANDS}`;
const CASTS = `
  <path class="ink" d="M67 188 Q70 196 76 198"/><path class="ink" d="M133 188 Q130 196 124 198"/>
  <rect x="64" y="192" width="40" height="18" rx="8" fill="#fff" class="ink" transform="rotate(10 84 201)"/>
  <rect x="96" y="192" width="40" height="18" rx="8" fill="#fff" class="ink" transform="rotate(-10 116 201)"/>
  <g stroke="#B9BDC6" stroke-width="1.4"><path d="M72 196 l6 12 M80 196 l6 12 M88 197 l6 12"/><path d="M108 197 l6 -12 M116 198 l6 -12 M124 198 l6 -12"/></g>
  <text x="74" y="207" font-family="Caveat" font-size="11" fill="${INK}" transform="rotate(10 84 201)">get well!</text>`;

const OUTFIT = {
  hoodie: (c = '#24345A') => `
    ${torso(c)}
    <path d="M80 160 Q100 180 120 160" fill="none" class="ink" stroke-width="2.4"/>
    <path d="M100 172 L100 230" stroke="#C9CCD3" stroke-width="1.6" stroke-dasharray="2.5 2"/>
    <circle cx="100" cy="174" r="2.2" fill="#C9CCD3"/>
    ${arms(c)}`,
  polo: (c = '#A9C6E4', casts = false) => `
    ${torso(c)}
    <g stroke="rgba(35,38,45,0.18)" stroke-width="1" fill="none">
      <path d="M80 182 l6 -4 l6 4 l6 -4 l6 4 l6 -4 l6 4 l6 -4 l6 4"/><path d="M80 198 l6 -4 l6 4 l6 -4 l6 4 l6 -4 l6 4 l6 -4 l6 4"/><path d="M80 214 l6 -4 l6 4 l6 -4 l6 4 l6 -4 l6 4 l6 -4 l6 4"/>
    </g>
    <path d="M100 168 L100 188" stroke="${INK}" stroke-width="1.6"/><circle cx="100" cy="176" r="1.6" fill="${INK}"/><circle cx="100" cy="184" r="1.6" fill="${INK}"/>
    <path d="M90 157 L84 170 L100 166 Z" fill="${c}" class="ink" stroke-width="2"/><path d="M110 157 L116 170 L100 166 Z" fill="${c}" class="ink" stroke-width="2"/>
    ${casts ? `<path d="M77 161 L62 184 L72 190 L81 176 Z" fill="${c}" class="ink"/><path d="M123 161 L138 184 L128 190 L119 176 Z" fill="${c}" class="ink"/>${CASTS}` : shortSleeves(c)}`,
  tee: (c) => `${torso(c, `<path d="M88 158 Q100 168 112 158" fill="none" stroke="#5E6370" stroke-width="1.6"/>`)}${shortSleeves(c)}`,
  sleeveless: (c = '#fff') => `
    <path d="M82 160 Q100 170 118 160 L126 230 L74 230 Z" fill="${c}" class="ink"/>
    <path class="ink" d="M80 164 Q64 194 62 224"/><path class="ink" d="M120 164 Q136 194 138 224"/>${HANDS}`,
  suit: () => `
    <path d="M74 160 Q100 152 126 160 L131 232 L69 232 Z" fill="#2B2E38" class="ink"/>
    <path d="M90 157 L100 198 L110 157 Z" fill="#fff" stroke="${INK}" stroke-width="2"/>
    <path d="M97 163 L103 163 L105 188 L100 196 L95 188 Z" fill="#5B7DB1" stroke="${INK}" stroke-width="1.6"/>
    <path class="ink" d="M90 157 L84 182 L99 199" stroke="#596070" stroke-width="2"/><path class="ink" d="M110 157 L116 182 L101 199" stroke="#596070" stroke-width="2"/>
    ${arms('#2B2E38')}`,
};

const person = ({ outfit, pants = '#4A5878', back = '', ears = false, front = '', face = '' }) =>
  `${back}${legs(pants)}${outfit}${ears ? EARS : ''}${head()}${front}${face}`;

const dots = (r = 3.4, y = 100) => `<circle cx="84" cy="${y}" r="${r}" fill="${INK}"/><circle cx="116" cy="${y}" r="${r}" fill="${INK}"/>`;
const brows = (w = 2.6, c = INK, y = 86) => `<path class="ink" stroke="${c}" stroke-width="${w}" d="M75 ${y} Q84 ${y - 4} 93 ${y}"/><path class="ink" stroke="${c}" stroke-width="${w}" d="M107 ${y} Q116 ${y - 4} 125 ${y}"/>`;
const nose = `<path class="ink" d="M100 102 Q103 110 98 113" stroke-width="2"/>`;
const grin = (y = 120) => `<path d="M80 ${y} Q100 ${y + 24} 120 ${y} Q100 ${y + 6} 80 ${y} Z" fill="#fff" class="ink" stroke-width="2.6"/><path d="M84 ${y + 3} Q100 ${y + 8} 116 ${y + 3}" stroke="${INK}" stroke-width="1.2" fill="none"/>`;
const softSmile = (y = 122) => `<path class="ink" d="M90 ${y} Q100 ${y + 6} 110 ${y}" stroke-width="2.4"/>`;
const curls = (R, n, r, a0, a1, fill) => Array.from({ length: n }, (_, i) => {
  const a = (a0 + (a1 - a0) * i / (n - 1)) * Math.PI / 180;
  return `<circle cx="${(100 + R * Math.cos(a)).toFixed(1)}" cy="${(98 + R * Math.sin(a)).toFixed(1)}" r="${r}" fill="${fill}" stroke="${INK}" stroke-width="2"/>`;
}).join('');

// ---------- Sangat (navy zip hoodie, swept-up hair); moods: proud, worried, shocked, asking ----------
const SANGAT_FACE = {
  proud: `${brows(3.4, INK, 86)}${dots(3.4)}${nose}${grin(120)}`,
  worried: `<path class="ink" stroke-width="3.4" d="M75 89 Q84 86 93 82"/><path class="ink" stroke-width="3.4" d="M107 82 Q116 86 125 89"/>
    ${dots(3.4)}${nose}<path class="ink" stroke-width="2.4" d="M86 126 q4 -4 7 0 q4 4 7 0 q4 -4 7 0 q4 4 7 0"/>
    <path d="M140 84 q5 9 0 13 q-5 -4 0 -13 Z" fill="#7FB6E8" stroke="${INK}" stroke-width="1.4"/>`,
  shocked: `<path class="ink" stroke-width="3.4" d="M74 80 Q84 74 93 79"/><path class="ink" stroke-width="3.4" d="M107 79 Q116 74 126 80"/>
    <circle cx="84" cy="99" r="7" fill="#fff" class="ink" stroke-width="2.2"/><circle cx="116" cy="99" r="7" fill="#fff" class="ink" stroke-width="2.2"/>
    <circle cx="84" cy="100" r="2.6" fill="${INK}"/><circle cx="116" cy="100" r="2.6" fill="${INK}"/>
    ${nose}<ellipse cx="100" cy="130" rx="7" ry="10" fill="${INK}"/>`,
  asking: `<path class="ink" stroke-width="3.4" d="M75 84 Q84 79 93 83"/><path class="ink" stroke-width="3.4" d="M107 83 Q116 79 125 84"/>
    ${dots(3.4)}${nose}<path d="M90 123 Q100 134 110 123 Z" fill="#fff" class="ink" stroke-width="2.4"/>`,
};
function sangat({ mood = 'proud', laptop = true } = {}) {
  return person({
    outfit: OUTFIT.hoodie('#24345A'), ears: true,
    front: `
      <path d="M48 100 Q40 60 56 40 Q60 24 78 30 Q84 12 102 20 Q114 8 126 24 Q144 22 148 42 Q160 58 152 100 Q148 78 136 70 Q118 62 100 64 Q78 62 64 72 Q52 82 48 100 Z" fill="#1E1B1A" class="ink"/>
      <path d="M70 46 Q90 26 112 30 M66 58 Q96 38 134 50 M84 40 Q104 22 128 34" stroke="#6A6560" stroke-width="1.6" fill="none"/>`,
    face: `${SANGAT_FACE[mood]}
      <path d="M89 116 Q100 113 111 116" stroke="#9AA0AA" stroke-width="2" fill="none"/>
      ${laptop ? `<g transform="rotate(-14 160 214)"><rect x="138" y="196" width="46" height="32" rx="3" fill="#F4EFE1" class="ink"/><circle cx="161" cy="212" r="4" fill="#2B63C9"/></g>` : ''}`,
  });
}

// ---------- Saumya (short hair, full beard, suit and blue tie) ----------
function saumya() {
  return person({
    outfit: OUTFIT.suit(), pants: '#2B2E38', ears: true,
    front: `
      <path d="M49 96 Q46 48 100 46 Q154 48 151 96 Q148 76 132 70 Q100 64 68 70 Q52 76 49 96 Z" fill="url(#buzz)" stroke="none"/>
      <path d="M58 64 Q64 54 74 50" stroke="#fff" stroke-width="3" stroke-linecap="round" fill="none" opacity="0.9"/>`,
    face: `
      <path d="M50 102 Q52 154 100 158 Q148 154 150 102 Q146 120 134 124 Q118 112 100 114 Q82 112 66 124 Q54 120 50 102 Z" fill="#1E1B1A" class="ink"/>
      ${brows(3.6, INK, 86)}${dots(3.4)}${nose}
      <path d="M85 126 Q100 140 115 126 Q100 130 85 126 Z" fill="#fff" stroke="#fff" stroke-width="1.5"/>`,
  });
}

// ---------- Akul (curly hair, dark rectangular glasses, light-blue knit polo) ----------
function akul({ casts = false } = {}) {
  return person({
    outfit: OUTFIT.polo('#A9C6E4', casts), ears: true,
    front: `
      <path d="M50 96 Q46 48 100 44 Q154 48 150 96 Q140 72 100 68 Q60 72 50 96 Z" fill="#1E1B1A" class="ink"/>
      ${curls(50, 12, 10, 190, 350, '#1E1B1A')}${curls(38, 7, 10, 215, 325, '#1E1B1A')}
      <g stroke="#3B3530" stroke-width="1.4" fill="none"><path d="M70 48 q4 -4 8 0"/><path d="M96 40 q4 -4 8 0"/><path d="M122 48 q4 -4 8 0"/></g>`,
    face: `
      ${brows(2.8, INK, 84)}${dots(3.2)}
      <rect x="69" y="90" width="28" height="19" rx="6" fill="rgba(160,190,215,0.18)" stroke="${INK}" stroke-width="3.6"/>
      <rect x="103" y="90" width="28" height="19" rx="6" fill="rgba(160,190,215,0.18)" stroke="${INK}" stroke-width="3.6"/>
      <path class="ink" d="M97 98 Q100 95 103 98" stroke-width="3"/><path class="ink" d="M69 96 L52 94 M131 96 L148 94" stroke-width="2.6"/>
      ${nose.replace('102', '108')}
      ${casts ? `<path class="ink" d="M88 128 Q100 120 112 128"/><path d="M134 112 q4 8 0 12 q-4 -4 0 -12 Z" fill="#7FB6E8" stroke="${INK}" stroke-width="1.4"/>` : grin(122)}`,
  });
}

// ---------- Yuanke (long hair, wispy bangs, dark roots to blonde, black tee) ----------
function yuanke() {
  const H = 'url(#yuankeHair)';
  return person({
    outfit: OUTFIT.tee('#23262D'), pants: '#2E3140',
    back: `<path d="M44 104 Q38 30 100 28 Q162 30 156 104 L160 242 Q146 254 130 242 L124 160 L76 160 L70 242 Q54 254 40 242 Z" fill="${H}" class="ink"/>`,
    front: `
      <path d="M54 104 Q50 46 100 42 Q150 46 146 104 Q144 84 134 74 L130 92 L124 76 L117 94 L110 77 L103 93 L97 77 L90 94 L83 77 L76 92 L70 76 Q58 84 54 104 Z" fill="#2A211D" class="ink" stroke-width="2.2"/>
<path d="M54 104 Q48 130 56 154 L66 152 Q60 130 63 108 Z" fill="${H}" class="ink" stroke-width="2.2"/>
      <path d="M146 104 Q152 130 144 154 L134 152 Q140 130 137 108 Z" fill="${H}" class="ink" stroke-width="2.2"/>`,
    face: `${dots(3.6, 102)}${nose.replace('102', '106')}${grin(122)}`,
  });
}

// ---------- Jiayu (long straight black hair, full bangs, gold clip, white top) ----------
function jiayu() {
  const K = '#17151A';
  return person({
    outfit: OUTFIT.tee('#FFFFFF'), pants: '#4A5878',
    back: `<path d="M44 104 Q38 30 100 28 Q162 30 156 104 L160 240 Q144 252 130 240 L124 160 L76 160 L70 240 Q56 252 40 240 Z" fill="${K}" class="ink"/>`,
    front: `
      <path d="M52 104 Q48 44 100 40 Q152 44 148 104 L146 90 Q100 94 54 90 Z" fill="${K}" class="ink"/>
<path d="M54 90 Q48 130 56 154 L66 152 Q60 130 63 108 Z" fill="${K}" class="ink" stroke-width="2.2"/>
      <path d="M146 90 Q152 130 144 154 L134 152 Q140 130 137 108 Z" fill="${K}" class="ink" stroke-width="2.2"/>
      <rect x="124" y="68" width="14" height="5" rx="2" fill="#D4AE3A" stroke="${INK}" stroke-width="1.2" transform="rotate(-30 131 70)"/>`,
    face: `
      <circle cx="84" cy="104" r="4.6" fill="${INK}"/><circle cx="116" cy="104" r="4.6" fill="${INK}"/>
      <circle cx="85.6" cy="102.4" r="1.4" fill="#fff"/><circle cx="117.6" cy="102.4" r="1.4" fill="#fff"/>
      <path class="ink" d="M78 100 l-3 -3 M122 100 l3 -3" stroke-width="1.6"/>
      ${softSmile(124)}`,
  });
}

// ---------- Jiaqing (long wavy dark-brown hair, side part, white sleeveless top) ----------
function jiaqing() {
  const B = '#3B2620';
  return person({
    outfit: OUTFIT.sleeveless('#FFFFFF'), pants: '#4A5878',
    back: `<path d="M44 104 Q38 30 100 28 Q162 30 156 104 Q170 130 156 156 Q170 182 158 206 Q164 228 150 244 L130 240 L124 160 L76 160 L70 240 L50 244 Q36 228 42 206 Q30 182 44 156 Q30 130 44 104 Z" fill="${B}" class="ink"/>`,
    front: `
      <path d="M52 112 Q48 46 84 40 L86 46 Q72 62 64 84 Q58 98 58 112 Z" fill="${B}" class="ink" stroke-width="2.2"/>
      <path d="M84 40 Q150 38 150 108 Q144 80 124 68 Q104 58 86 46 Z" fill="${B}" class="ink" stroke-width="2.2"/>
      <path d="M146 104 Q156 128 144 156 L134 154 Q142 128 136 108 Z" fill="${B}" class="ink" stroke-width="2.2"/>
      <path d="M56 110 Q46 132 56 156 L66 154 Q58 132 64 114 Z" fill="${B}" class="ink" stroke-width="2.2"/>`,
    face: `${brows(2.2, '#3B2620', 88)}${dots(3.4, 102)}${nose.replace('102', '106')}${softSmile(124)}`,
  });
}

// ---------- cheese burst (what Pavlos turns into in 2.4) ----------
function cheeseBurst() {
  const wedge = (x, y, rot, s = 1) => `
    <g transform="translate(${x} ${y}) rotate(${rot}) scale(${s})">
      <path d="M0 0 L44 -14 L44 12 L0 16 Z" fill="#FFD84D" class="ink" stroke-width="2.4"/>
      <path d="M0 0 L44 -14" class="ink" stroke-width="2.4"/>
      <circle cx="16" cy="6" r="3" fill="#E9B92A"/><circle cx="32" cy="0" r="4" fill="#E9B92A"/><circle cx="34" cy="8" r="2" fill="#E9B92A"/>
    </g>`;
  return `
    <g stroke="${INK}" stroke-width="2.4" stroke-linecap="round" fill="none">
      <path d="M100 150 L100 118"/><path d="M100 150 L132 126"/><path d="M100 150 L68 126"/><path d="M100 150 L140 158"/><path d="M100 150 L60 158"/>
    </g>
    <text x="100" y="58" text-anchor="middle" font-family="Kalam" font-weight="700" font-size="30" fill="#D2372C">KA-BRIE!</text>
    ${wedge(30, 96, -20)}${wedge(118, 84, 18, 0.9)}${wedge(70, 170, 8, 1.1)}${wedge(126, 196, -30, 0.8)}${wedge(22, 214, 24, 0.85)}
    <!-- the glasses survive -->
    <g transform="translate(78 248) rotate(-8)">
      <rect x="0" y="0" width="22" height="11" rx="4" fill="none" stroke="${INK}" stroke-width="3"/>
      <rect x="28" y="0" width="22" height="11" rx="4" fill="none" stroke="${INK}" stroke-width="3"/>
      <path d="M22 5 Q25 2 28 5" fill="none" stroke="${INK}" stroke-width="2.4"/>
    </g>`;
}

// ---------- crowd: tiny generic users (viewBox 0 0 40 72) ----------
const MINI_HAIR = ['#1E1B1A', '#4A3426', '#7A4A2A', '#C9A25E', '#23262D', '#5B3A29'];
const MINI_SHIRT = ['#E8A65A', '#A9C6E4', '#F28B82', '#9FD6A8', '#FFE35A', '#C7B5E8', '#F4EFE1'];
function miniUser(i, { happy = true } = {}) {
  const hair = MINI_HAIR[i % MINI_HAIR.length], shirt = MINI_SHIRT[(i * 3) % MINI_SHIRT.length];
  const long = i % 3 === 1;
  return `<svg viewBox="0 0 40 72" class="mini"><g stroke="${INK}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
    ${long ? `<path d="M8 16 Q6 2 20 2 Q34 2 32 16 L34 34 L6 34 Z" fill="${hair}"/>` : ''}
    <path d="M13 26 L27 26 L29 46 L11 46 Z" fill="${shirt}"/>
    <path d="M13 28 L6 42 M27 28 L34 42 M16 46 L14 66 M24 46 L26 66" fill="none"/>
    <circle cx="20" cy="14" r="11" fill="#fff"/>
    ${long ? `<path d="M9 13 Q10 4 20 4 Q30 4 31 13 Q24 8 20 9 Q14 8 9 13 Z" fill="${hair}"/>` : `<path d="M9 12 Q9 3 20 3 Q31 3 31 12 Q25 8 20 8 Q14 8 9 12 Z" fill="${hair}"/>`}
    <circle cx="16" cy="15" r="1.3" fill="${INK}" stroke="none"/><circle cx="24" cy="15" r="1.3" fill="${INK}" stroke="none"/>
    ${happy ? '<path d="M16 19 Q20 22 24 19" fill="none"/>' : '<path d="M16 21 Q20 18 24 21" fill="none"/>'}
  </g></svg>`;
}

const figure = (inner, label) => `<svg viewBox="0 0 200 310" class="figure" role="img" aria-label="${label}"><g filter="url(#rough)">${inner}</g></svg>`;
const pavlosAngry = () => pavlos({ angry: true });
const akulCasts = () => akul({ casts: true });
const pavlosKick = () => pavlos({ kick: true });
const pavlosJoy = () => pavlos({ joy: true });
return { figure, alyssa, pavlos, pavlosAngry, pavlosKick, pavlosJoy, akulCasts, cheeseBurst, sangat, saumya, akul, yuanke, jiayu, jiaqing, miniUser, INK };
})();
