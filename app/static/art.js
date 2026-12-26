// Original dish illustrations, drawn as SVG so the app needs no image files.
// dishArt(name) picks a drawing from the dish name.

const circle = (x, y, r, fill, extra = '') => '<circle cx="' + x + '" cy="' + y + '" r="' + r + '" fill="' + fill + '" ' + extra + '/>'
const path = (d, fill, extra = '') => '<path d="' + d + '" fill="' + fill + '" ' + extra + '/>'
const line = (d, color, width) => path(d, 'none', 'stroke="' + color + '" stroke-width="' + width + '" stroke-linecap="round" stroke-linejoin="round"')
const box = (x, y, w, h, r, fill, turn = 0) => '<rect x="' + x + '" y="' + y + '" width="' + w + '" height="' + h + '" rx="' + r + '" fill="' + fill + '" transform="rotate(' + turn + ' ' + (x + w / 2) + ' ' + (y + h / 2) + ')"/>'
const shadow = circle(60, 69, 46, '#0003')
const plate = shadow + circle(60, 62, 46, '#f6f1e7') + circle(60, 62, 37, '#e9e1d1')
const bowl = (rim, inside) => shadow + circle(60, 62, 46, rim) + circle(60, 62, 39, inside)
const leaf = (x, y, turn) => '<ellipse cx="' + x + '" cy="' + y + '" rx="5" ry="2.6" fill="#3f8f45" transform="rotate(' + turn + ' ' + x + ' ' + y + ')"/>'
const herbs = leaf(52, 44, 30) + leaf(76, 58, -40) + leaf(48, 80, 70)

// Scatter short strokes in a circle. The same numbers every time, so a dish always looks the same.
function grains(colors, count = 90) {
  let out = '', a = 0
  for (let i = 0; i < count; i++) {
    a += 2.39996
    const r = 35 * Math.sqrt(i / count), x = 60 + r * Math.cos(a), y = 62 + r * Math.sin(a), t = i * 1.7
    out += line('M' + (x - 2.6 * Math.cos(t)).toFixed(1) + ' ' + (y - 2.6 * Math.sin(t)).toFixed(1) + 'L' + (x + 2.6 * Math.cos(t)).toFixed(1) + ' ' + (y + 2.6 * Math.sin(t)).toFixed(1), colors[i % colors.length], 2.1)
  }
  return out
}
const paneer = (x, y, t) => box(x, y, 15, 15, 3, '#fff3d6', t) + box(x + 2, y + 2, 11, 5, 2, '#e8b765', t)
const meat = (x, y, t, c = '#b4551f') => '<ellipse cx="' + x + '" cy="' + y + '" rx="12" ry="8" fill="' + c + '" transform="rotate(' + t + ' ' + x + ' ' + y + ')"/>' + line('M' + (x - 5) + ' ' + (y - 2) + 'l8 -2', '#ffffff55', 2)
const ball = (x, y, r, c) => circle(x, y, r, c) + circle(x - r / 3, y - r / 3, r / 4, '#ffffff88')

const biryani = bowl('#9a5a2a', '#f3c65a') + grains(['#fff0c2', '#f7a72f', '#ffe08a'])
const egg = (x, y) => ball(x, y, 10, '#fffaf0') + circle(x, y, 4.5, '#f3a81f')

const DRAW = {
  vegbiryani: biryani + [[44, 50], [76, 48], [62, 76]].map(p => ball(p[0], p[1], 7, '#6fae4c')).join('') + box(52, 56, 14, 6, 3, '#f28c28', 30) + box(74, 66, 14, 6, 3, '#f28c28', -40) + herbs,
  paneerbiryani: biryani + paneer(38, 42, 14) + paneer(66, 46, -20) + paneer(50, 70, 32) + herbs,
  eggbiryani: biryani + egg(46, 50) + egg(74, 54) + egg(58, 80) + herbs,
  dosa: plate + path('M18 80Q48 30 100 40Q110 48 100 57Q62 62 36 94Q18 96 18 80Z', '#d98a2b') + path('M24 80Q52 40 98 45Q66 54 34 88Z', '#f0b454') + line('M40 74Q60 54 84 49', '#c4761f', 2) + circle(76, 82, 12, '#fff') + circle(76, 82, 9, '#79b657') + circle(98, 74, 9, '#fff') + circle(98, 74, 6.5, '#d8452b'),
  idli: plate + ball(46, 50, 16, '#fffdf6') + ball(74, 48, 16, '#fffaf0') + ball(50, 78, 16, '#fffdf6') + circle(80, 80, 14, '#8d8d93') + circle(80, 80, 11, '#d9772b') + leaf(80, 78, 20),
  vada: plate + [[46, 48], [76, 54], [54, 80]].map(p => circle(p[0], p[1], 11, 'none', 'stroke="#c77a28" stroke-width="11"') + circle(p[0], p[1], 14, 'none', 'stroke="#e7a550" stroke-width="2"')).join('') + circle(86, 82, 11, '#fff') + circle(86, 82, 8, '#eef3e4'),
  paneer: bowl('#2b2b30', '#e4632a') + paneer(36, 46, 12) + paneer(62, 40, -18) + paneer(50, 66, 30) + paneer(73, 62, 8) + line('M34 70q12 10 26 2t26 4', '#ffe2b8', 3) + herbs,
  curry: bowl('#2b2b30', '#d9541e') + meat(48, 50, 20) + meat(74, 54, -30) + meat(56, 76, -10) + line('M32 64q14 -8 28 0t28 -2', '#ffd9a8', 3) + herbs,
  dal: bowl('#8d8d93', '#6b2f1c') + circle(60, 62, 30, '#7d3a22') + line('M42 58q18 -16 36 0t-18 18t-10 -14', '#ffe9cf', 4) + herbs,
  chicken: bowl('#2b2b30', '#7a2412') + meat(46, 50, 30, '#a8401a') + meat(74, 52, -20, '#b84c1f') + meat(60, 76, 5, '#a8401a') + line('M40 74l8 -4M76 72l7 5', '#e8351f', 4) + herbs,
  biryani: biryani + meat(46, 50, 25) + meat(74, 56, -25) + meat(56, 78, 5) + herbs,
  rice: bowl('#e9e4da', '#fff7e2') + grains(['#ffffff', '#f3e3b0', '#e7c766']) + leaf(48, 52, 10) + leaf(72, 72, 60) + leaf(70, 46, -30),
  friedrice: bowl('#22222a', '#e39a35') + grains(['#ffe3a1', '#d8452b', '#fff3d0', '#5fa84d', '#f3b13e']) + line('M88 14L52 66M98 20L60 70', '#7a3b1c', 3.5),
  noodles: bowl('#22222a', '#c86a1f') + [0, 1, 2, 3, 4, 5].map(i => line('M' + (28 + i * 2) + ' ' + (44 + i * 7) + 'q12 -12 24 0t24 0t' + (16 - i) + ' -2', i % 2 ? '#ffd98c' : '#f3b84e', 4)).join('') + leaf(50, 60, 40) + leaf(74, 76, -20) + line('M88 14L52 62M98 20L60 66', '#7a3b1c', 3.5),
  manchurian: bowl('#22222a', '#8a2c14') + [[46, 48], [70, 44], [84, 64], [62, 66], [42, 72], [66, 86]].map(p => ball(p[0], p[1], 10, '#a34a1c')).join('') + herbs,
  bread: plate + circle(60, 62, 36, '#d79a4e') + circle(60, 62, 31, '#e9b66c') + [[46, 50], [72, 48], [58, 68], [78, 70], [44, 76], [62, 86]].map((p, i) => circle(p[0], p[1], 3 + i % 3, '#a8642a')).join('') + box(52, 54, 15, 13, 3, '#fff2b0', 14),
  bhature: plate + circle(48, 52, 26, '#e9b257') + circle(42, 46, 14, '#f5cd80') + circle(80, 74, 20, '#8d8d93') + circle(80, 74, 16, '#8a4a1c') + [[74, 70], [84, 68], [80, 80], [88, 78]].map(p => ball(p[0], p[1], 4.5, '#d9a255')).join(''),
  bun: shadow + path('M22 62Q22 26 60 26Q98 26 98 62Z', '#d98d3a') + path('M32 48Q38 34 56 33', 'none', 'stroke="#f3bd78" stroke-width="4" stroke-linecap="round"') + box(20, 60, 80, 9, 4, '#6fae4c') + box(24, 67, 72, 13, 6, '#b05a22') + box(22, 78, 76, 7, 3, '#d8452b') + path('M22 86H98Q98 104 80 104H40Q22 104 22 86Z', '#e4a457'),
  puri: plate + [[42, 46], [66, 40], [86, 58], [60, 64], [38, 74], [66, 88], [84, 82]].map(p => ball(p[0], p[1], 11, '#dba04a') + circle(p[0] + 1, p[1] + 1, 5, '#4c7a34')).join(''),
  chaat: bowl('#e9e4da', '#d8a24a') + grains(['#ffe3a1', '#c9812e', '#fff3d0'], 60) + [[46, 50], [72, 46], [60, 72], [82, 70]].map(p => ball(p[0], p[1], 7, '#d8452b')).join('') + line('M34 66q14 -10 28 0t26 -2', '#fffaf0', 4) + herbs,
  roll: shadow + '<g transform="rotate(-32 60 62)">' + box(14, 46, 92, 32, 15, '#e3a552') + box(54, 44, 54, 36, 6, '#f6f1e7') + line('M62 48v28M72 48v28M82 48v28M92 48v28', '#d6ccb8', 2) + circle(24, 62, 12, '#7a3b1c') + circle(21, 58, 4, '#6fae4c') + circle(28, 66, 4, '#d8452b') + '</g>',
  salad: bowl('#f6f1e7', '#5f9e4f') + [[44, 46, 20], [70, 42, -30], [84, 64, 60], [58, 66, 0], [40, 74, -50], [68, 86, 30]].map((p, i) => '<ellipse cx="' + p[0] + '" cy="' + p[1] + '" rx="15" ry="8" fill="' + (i % 2 ? '#8fcf6a' : '#3f8f45') + '" transform="rotate(' + p[2] + ' ' + p[0] + ' ' + p[1] + ')"/>').join('') + ball(56, 50, 7, '#e24a30') + ball(76, 74, 7, '#e24a30') + ball(46, 62, 5, '#fff3d6'),
  jamun: bowl('#f6f1e7', '#e7a83e') + ball(46, 52, 15, '#6e2c12') + ball(75, 54, 15, '#7d3517') + ball(59, 80, 15, '#6e2c12') + leaf(60, 60, 20),
  rasmalai: bowl('#b9c4cf', '#ffe9ad') + ball(46, 52, 15, '#fff8df') + ball(75, 54, 15, '#fff8df') + ball(59, 80, 15, '#fff8df') + leaf(46, 50, 20) + leaf(76, 52, 70) + leaf(60, 78, -30) + line('M34 72l6 3M84 74l6 -4', '#e8801f', 2.5),
  custard: shadow + path('M26 34H94L84 100Q60 110 36 100Z', '#ffffff66') + path('M31 52H89L82 97Q60 105 38 97Z', '#ffd66b') + path('M33 66H87L85 80H35Z', '#ffe9a8') + ball(46, 48, 9, '#e24a30') + ball(63, 44, 9, '#7cc142') + ball(78, 49, 9, '#f28c28'),
  brownie: plate + path('M28 58L60 40L92 58L60 76Z', '#5b2c17') + path('M28 58V76L60 94V76Z', '#3d1b0c') + path('M92 58V76L60 94V76Z', '#4a2210') + line('M44 56q8 -8 16 0t16 0', '#f6e3cf', 4),
  chikki: plate + '<g transform="rotate(-14 60 62)">' + box(30, 38, 60, 48, 5, '#b9691f') + [[38, 46], [52, 44], [66, 48], [80, 45], [42, 60], [57, 58], [72, 62], [83, 60], [38, 75], [52, 73], [66, 77], [80, 74]].map(p => ball(p[0], p[1], 5.5, '#efc27a')).join('') + line('M60 38v48M30 62h60', '#8f4d12', 2) + '</g>',
  prawn: bowl('#2b2b30', '#e8842a') + [[50, 52, 0], [72, 72, 170]].map(p => '<g transform="translate(' + p[0] + ' ' + p[1] + ') rotate(' + p[2] + ')">' + line('M-16 6Q-14 -14 4 -14Q20 -12 16 6', '#ff7a4d', 11) + line('M-14 -4l6 3M-4 -13l2 7M9 -13l-3 7M17 -3l-7 1', '#ffd0b5', 2.5) + path('M-20 6l-5 10l9 -2l7 5l-2 -13Z', '#ff9a72') + '</g>').join('') + herbs,
  fish: plate + path('M20 62Q44 34 82 54L100 42V82L82 70Q44 90 20 62Z', '#c9742a') + path('M26 62Q46 44 78 58', 'none', 'stroke="#f0b06a" stroke-width="3" stroke-linecap="round"') + circle(36, 58, 3, '#2b1408') + line('M50 52l6 18M62 50l5 20M74 53l3 14', '#8f4a16', 3) + circle(48, 88, 8, '#ffe14d') + line('M48 81v14M41 88h14', '#fff', 1.5),
  crab: bowl('#2b2b30', '#a8401a') + line('M38 60L24 50M38 68L22 68M40 76L26 86M82 60L96 50M82 68L98 68M80 76L94 86', '#ff6a3d', 5) + '<ellipse cx="60" cy="68" rx="25" ry="18" fill="#ff6a3d"/>' + path('M34 44Q28 26 44 28Q38 34 46 38Q44 50 34 44Z', '#ff6a3d') + path('M86 44Q92 26 76 28Q82 34 74 38Q76 50 86 44Z', '#ff6a3d') + circle(52, 56, 3, '#1c0d06') + circle(68, 56, 3, '#1c0d06') + line('M50 74q10 6 20 0', '#ffd0b5', 2.5),
  thali: shadow + circle(60, 62, 48, '#c9ccd2') + circle(60, 62, 43, '#aeb2ba') + circle(60, 64, 15, '#fffaf0') + [['#e4632a', 34, 46], ['#f3c65a', 60, 32], ['#5f9e4f', 86, 46], ['#7d3a22', 84, 80], ['#fff6da', 36, 80]].map(b => circle(b[1], b[2], 12, '#e8eaee') + circle(b[1], b[2], 9.5, b[0])).join('') + leaf(60, 62, 20),
}

// The first match wins, so specific names come before general ones.
const DISHES = [
  [/dosa/, 'dosa', '#1f6f5c'], [/idli/, 'idli', '#2456a6'], [/medu vada/, 'vada', '#7a2f8f'], [/upma|lemon rice/, 'rice', '#d9601f'],
  [/khichdi|jeera/, 'rice', '#3b7a3f'], [/paneer biryani/, 'paneerbiryani', '#5a2ca0'], [/veg dum biryani/, 'vegbiryani', '#1f6f5c'],
  [/egg biryani/, 'eggbiryani', '#2456a6'], [/biryani/, 'biryani', '#8f1f3f'], [/fried rice/, 'friedrice', '#b3261e'],
  [/noodle/, 'noodles', '#5b2bb5'], [/manchurian/, 'manchurian', '#e0a21a'], [/salad/, 'salad', '#ef7f5a'], [/chikki/, 'chikki', '#0f6d8c'],
  [/chilli paneer/, 'paneer', '#125e4d'], [/paneer/, 'paneer', '#5a2ca0'], [/dal/, 'dal', '#e08a1e'], [/paratha/, 'bread', '#a32650'],
  [/bhature/, 'bhature', '#1d6fa5'], [/vada pav|pav bhaji|dabeli/, 'bun', '#c0322b'], [/pani puri/, 'puri', '#1e7f8a'],
  [/bhel|chaat/, 'chaat', '#4a3bb0'], [/roll/, 'roll', '#e2622b'], [/jamun/, 'jamun', '#b02a6b'], [/rasmalai/, 'rasmalai', '#2b7a78'],
  [/custard/, 'custard', '#3a53c5'], [/brownie/, 'brownie', '#e58fa8'], [/prawn/, 'prawn', '#0d5c7d'], [/crab/, 'crab', '#1b4b8f'],
  [/fish/, 'fish', '#157a6e'], [/thali/, 'thali', '#b5481d'], [/grilled/, 'chicken', '#3f7d3a'], [/chettinad|kung pao/, 'chicken', '#e0a21a'], [/./, 'curry', '#6d2140'],
]

export function dishArt(name) {
  const [, drawing, color] = DISHES.find(d => d[0].test(name.toLowerCase()))
  return '<svg viewBox="0 0 120 150" preserveAspectRatio="xMidYMid slice" aria-hidden="true"><rect width="120" height="150" fill="' + color + '"/>' + circle(98, 16, 46, '#ffffff14') + DRAW[drawing] + '</svg>'
}
