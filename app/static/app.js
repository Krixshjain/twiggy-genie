import { dishArt } from './art.js'

/* ---------- small helpers ---------- */
const $ = id => document.getElementById(id)
const ICONS = {
  plus: 'M12 5v14M5 12h14', chat: 'M4 5h16v11H10l-5 4v-4H4z', search: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM16 16l4.500 4.500',
  bag: 'M5 8h14l1 12H4zM9 8a3 3 0 0 1 6 0', user: 'M12 4a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM4.500 20c.8-3.800 3.700-5.500 7.500-5.500s6.700 1.700 7.500 5.500',
  sound: 'M4 10v4h3.500L12 18V6l-4.500 4zM15.500 9a4 4 0 0 1 0 6M18 6.500a8 8 0 0 1 0 11', exit: 'M10 4H5v16h5M14 8l4 4-4 4M18 12H9',
  menu: 'M4 7h16M4 12h16M4 17h16', back: 'M14 6l-6 6 6 6', close: 'M6 6l12 12M18 6L6 18', cart: 'M3 5h3l2 10h9.500l2-7H7M9 19.500h.01M16.500 19.500h.01',
  mic: 'M12 4a2.500 2.500 0 0 0-2.500 2.500v5a2.500 2.500 0 0 0 5 0v-5A2.500 2.500 0 0 0 12 4zM6 11.500a6 6 0 0 0 12 0M12 17.500V21', send: 'M12 19V5M6 11l6-6 6 6',
  copy: 'M9 9h10v11H9zM5 15V4h10',
}
const icon = name => '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="' + ICONS[name] + '"/></svg>'
document.querySelectorAll('[data-icon]').forEach(e => e.insertAdjacentHTML('afterbegin', icon(e.dataset.icon)))

// Text always goes in as text, never as HTML, so nothing from a menu or the AI can run as code.
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag)
  for (const [key, value] of Object.entries(props)) {
    if (key.startsWith('on')) node[key] = value
    else if (value !== undefined && value !== false) node.setAttribute(key, value === true ? '' : value)
  }
  node.append(...children.filter(c => c !== null && c !== undefined))
  return node
}
const art = name => { const t = document.createElement('template'); t.innerHTML = dishArt(name); return t.content.firstChild }
const row = (left, right, cls = '') => el('div', { class: 'row ' + cls }, el('span', {}, left), el('span', {}, right))
const rupees = n => '₹' + n.toLocaleString('en-IN')
const vegMark = type => el('span', { class: 'veg ' + type, role: 'img', 'aria-label': { veg: 'Vegetarian', egg: 'Contains egg', nonveg: 'Non-vegetarian' }[type] })
const save = {
  get(key) { try { return localStorage.getItem(key) } catch { return null } },
  set(key, value) { try { value ? localStorage.setItem(key, value) : localStorage.removeItem(key) } catch { /* private window */ } },
}

let toastTimer
function toast(message) {
  $('toast').textContent = message
  $('toast').hidden = false
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => { $('toast').hidden = true }, 3200)
}
function ask(title, text, yes) {
  $('askTitle').textContent = title; $('askText').textContent = text; $('askYes').textContent = yes
  $('ask').returnValue = ''
  $('ask').showModal()
  return new Promise(done => { $('ask').onclose = () => done($('ask').returnValue === 'yes') })
}
$('askYes').onclick = () => $('ask').close('yes')
$('askNo').onclick = () => $('ask').close('no')

/* ---------- server ---------- */
let token = save.get('twiggy')
const headers = () => ({ 'Content-Type': 'application/json', ...(token && { Authorization: 'Bearer ' + token }) })

async function api(method, url, body) {
  let response
  try { response = await fetch(url, { method, headers: headers(), body: body && JSON.stringify(body) }) }
  catch { throw Error('Could not reach Twiggy. Check your connection and try again.') }
  const data = await response.json().catch(() => ({}))
  if (response.ok) return data
  if (response.status === 401 && token) { signOut(); throw Error('Please log in again.') }
  const detail = Array.isArray(data.detail) ? data.detail[0].msg : data.detail
  throw Object.assign(Error(data.error?.message || detail || 'Something went wrong. Please try again.'), { code: data.error?.code })
}
// Server-sent events through fetch, because EventSource cannot send the login token.
async function stream(method, url, body, onEvent, signal) {
  const response = await fetch(url, { method, headers: headers(), body: body && JSON.stringify(body), signal })
  if (response.status === 401) { signOut(); throw Error('Please log in again.') }
  if (!response.ok) throw Error('Twiggy could not answer. Please try again.')
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) return
    buffer += value
    const parts = buffer.split('\n\n')
    buffer = parts.pop()
    for (const part of parts) if (part.startsWith('data: ')) onEvent(JSON.parse(part.slice(6)))
  }
}

/* ---------- state ---------- */
const EMPTY = { items: [], total: 0, restaurant_name: null }
let me = null, cart = EMPTY, orders = [], busy = false, chatTitle = 'New order'
const following = new Map()  // order id -> AbortController
const finished = o => o.status === 'DELIVERED' || o.status === 'CANCELLED'

/* ---------- pages ---------- */
const TITLES = { explore: 'Explore', orders: 'Your orders', profile: 'Your profile', menu: 'Menu' }
const page = () => location.hash.slice(1).split('/')
function go(name) { if (location.hash === '#' + name) showPage(); else location.hash = name }
function showPage() {
  if (!me) return
  let [name, id] = page()
  if (!$('view-' + name)) name = 'chat'
  document.querySelectorAll('.view').forEach(v => { v.hidden = v.id !== 'view-' + name })
  document.querySelectorAll('[data-go]').forEach(b => {
    if (b.dataset.go === (name === 'menu' ? 'explore' : name)) b.setAttribute('aria-current', 'page'); else b.removeAttribute('aria-current')
  })
  $('back').hidden = name !== 'menu'
  setTitle(name === 'chat' ? chatTitle : TITLES[name], name === 'chat' || name === 'explore' ? describeMe() : '')
  closeDrawers()
  if (name === 'explore') explore()
  if (name === 'menu') openMenu(id)
  if (name === 'orders') { drawOrders(); refreshOrders() }
  if (name === 'profile') { $('profileFields').replaceChildren(...profileFields(me)); $('profileError').textContent = '' }
}
function setTitle(title, tail = '') { $('title').textContent = title; $('tail').textContent = tail; document.title = title + ' | Twiggy Genie' }
const DIET = { veg: 'Vegetarian', jain: 'Jain', eggetarian: 'Eggetarian', nonveg: 'Non-vegetarian' }
const describeMe = () => me.city + ', ' + DIET[me.diet].toLowerCase() + (me.allergens.length ? ', no ' + me.allergens.join(', ').replaceAll('_', ' ') : '')
function closeDrawers() { $('app').classList.remove('show-side', 'show-basket') }

addEventListener('hashchange', showPage)
document.querySelectorAll('[data-go]').forEach(b => { b.onclick = () => go(b.dataset.go) })
$('back').onclick = () => go('explore')
$('openSide').onclick = () => $('app').classList.add('show-side')
$('openBasket').onclick = () => $('app').classList.add('show-basket')
$('closeBasket').onclick = $('scrim').onclick = closeDrawers
addEventListener('keydown', e => { if (e.key === 'Escape') closeDrawers() })

/* ---------- sign up, log in, profile ---------- */
const ALLERGENS = { peanut: 'Peanut', tree_nut: 'Tree nuts', dairy: 'Dairy', gluten: 'Gluten', soy: 'Soy', egg: 'Egg', shellfish: 'Shellfish' }
function profileFields(p = {}) {
  const select = (name, options, value) => el('select', { class: 'field', name }, ...options.map(([v, label]) => el('option', { value: v, selected: v === value }, label)))
  const cities = ['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune'].map(c => [c, c])
  return [
    el('label', {}, 'Name', el('input', { class: 'field', name: 'name', required: true, maxlength: 80, autocomplete: 'name', value: p.name ?? '' })),
    el('div', { class: 'two' }, el('label', {}, 'City', select('city', cities, p.city)), el('label', {}, 'Diet', select('diet', Object.entries(DIET), p.diet))),
    el('label', {}, 'Delivery address', el('input', { class: 'field', name: 'address', required: true, minlength: 3, maxlength: 300, autocomplete: 'street-address', value: p.address ?? '' })),
    el('label', {}, 'Usual budget per order (₹)', el('input', { class: 'field', name: 'budget', type: 'number', min: 1, max: 100000, required: true, value: p.budget ?? 500 })),
    el('fieldset', {}, el('legend', {}, 'Allergies'), el('div', { class: 'picks' }, ...Object.entries(ALLERGENS).map(([value, label]) =>
      el('label', {}, el('input', { type: 'checkbox', name: 'allergens', value, checked: (p.allergens ?? []).includes(value) }), el('span', {}, label))))),
  ]
}
function readForm(form, hasProfile = true) {
  const data = new FormData(form), body = Object.fromEntries(data)
  if (hasProfile) { body.allergens = data.getAll('allergens'); body.budget = Number(body.budget) }
  return body
}
let joining = true
function drawAuth() {
  $('joinFields').replaceChildren(...(joining ? profileFields() : []))
  $('joinFields').style.display = joining ? 'grid' : 'none'
  $('authTitle').textContent = joining ? 'Create your account' : 'Welcome back'
  $('authLead').textContent = joining ? 'It takes a minute, and keeps unsafe dishes out of your cart.' : 'Log in to carry on where you left off.'
  $('authGo').textContent = joining ? 'Create account' : 'Log in'
  $('authSwap').textContent = joining ? 'I already have an account' : 'I need an account'
  $('authForm').password.autocomplete = joining ? 'new-password' : 'current-password'
  $('authError').textContent = ''
}
$('authSwap').onclick = () => { joining = !joining; drawAuth() }
$('authForm').onsubmit = async e => {
  e.preventDefault()
  $('authGo').disabled = true
  $('authError').textContent = ''
  try {
    token = (await api('POST', joining ? '/api/auth/signup' : '/api/auth/login', readForm(e.target, joining))).token
    save.set('twiggy', token)
    e.target.reset()
    await start()
  } catch (error) { $('authError').textContent = error.message }
  $('authGo').disabled = false
}
$('profileForm').onsubmit = async e => {
  e.preventDefault()
  try {
    me = await api('PUT', '/api/me', readForm(e.target))
    cart = await api('GET', '/api/cart')
    drawMe(); drawCart(); closeTickets()
    toast('Profile saved')
  } catch (error) { $('profileError').textContent = error.message }
}
function drawMe() { $('avatar').textContent = me.name.trim().charAt(0).toUpperCase() || 'T' }
function signOut() {
  if (token) fetch('/api/auth/logout', { method: 'POST', headers: headers() }).catch(() => {})
  token = null; me = null; cart = EMPTY; orders = []; busy = false
  save.set('twiggy', null)
  following.forEach(c => c.abort()); following.clear()
  window.speechSynthesis?.cancel()
  $('log').replaceChildren()
  history.replaceState(null, '', location.pathname)
  joining = false; drawAuth(); show('auth')
}
$('logout').onclick = signOut

/* ---------- dish cards ---------- */
function dishCard(number, d, restaurant) {
  return el('button', { class: 'card', type: 'button', 'aria-label': 'Add ' + d.name + ' from ' + restaurant + ', ' + rupees(d.price), onclick: () => addDish(d.dish_id) },
    art(d.name), el('span', { class: 'num' }, String(number)), vegMark(d.veg_type),
    el('span', { class: 'info' }, el('span', {}, el('span', { class: 'star', style: 'display:inline' }, '★ '), d.rating + '  ' + rupees(d.price)), el('strong', {}, d.name), el('span', {}, restaurant)))
}
// Five different dishes, one per restaurant where possible.
function variety(restaurants) {
  const seen = new Set(), picked = []
  for (const level of [0, 1, 2]) for (const r of restaurants) {
    const d = r.top_dishes[level], base = d?.name.split(' (')[0]
    if (d && !seen.has(base) && picked.length < 5) { seen.add(base); picked.push([d, r.name]) }
  }
  return picked
}

/* ---------- cart ---------- */
async function addDish(id, quantity = 1, quiet = false) {
  try {
    try { cart = await api('POST', '/api/cart/items', { dish_id: id, quantity }) }
    catch (error) {
      if (error.code !== 'DIFFERENT_RESTAURANT') throw error
      if (!await ask('Start a new cart?', 'Your cart has dishes from ' + cart.restaurant_name + '. Adding this one will empty it.', 'Start a new cart')) return false
      cart = await api('POST', '/api/cart/items', { dish_id: id, quantity, replace_cart: true })
    }
    closeTickets(); drawCart()
    if (!quiet) toast('Added to your cart')
    return true
  } catch (error) { toast(error.message); return false }
}
async function setQuantity(item, quantity) {
  try { cart = await api('PUT', '/api/cart/items/' + item.dish_id, { quantity }); closeTickets(); drawCart() }
  catch (error) { toast(error.message) }
}
function drawCart() {
  const count = cart.items.reduce((n, i) => n + i.quantity, 0)
  $('cartCount').textContent = count ? String(count) : ''
  if (!count) { $('cart').replaceChildren(el('p', { class: 'muted' }, 'Nothing here yet. Tap a dish, or tell Genie what you feel like eating.')); return }
  $('cart').replaceChildren(
    el('p', { class: 'muted small' }, 'From ' + cart.restaurant_name),
    ...cart.items.map(i => el('div', { class: 'line' }, art(i.name), el('div', {}, row(i.name, rupees(i.line_total)),
      el('div', { class: 'qty' },
        el('button', { type: 'button', 'aria-label': 'One less ' + i.name, onclick: () => setQuantity(i, i.quantity - 1) }, '−'), String(i.quantity),
        el('button', { type: 'button', 'aria-label': 'One more ' + i.name, onclick: () => setQuantity(i, i.quantity + 1) }, '+')),
      i.problem && el('p', { class: 'bad' }, i.problem.split(': ').slice(1).join(': '))))),
    row('Total', rupees(cart.total), 'total'),
    el('p', { class: 'muted small' }, 'Arrives in about ' + cart.eta_minutes + ' minutes'),
    el('button', { class: 'btn go', type: 'button', onclick: reviewCart }, 'Review order'))
}
// Ordering from the cart uses the same preview and confirmation id as the chat, without needing the AI.
async function reviewCart() {
  try { const preview = await api('POST', '/api/orders/preview', {}); go('chat'); closeDrawers(); say(ticket(preview, () => placeOrder(preview.confirmation_id, preview.cart.total))) }
  catch (error) { toast(error.message) }
}
async function placeOrder(confirmationId, total) {
  closeTickets()
  try {
    const result = await api('POST', '/api/orders', { confirmation_id: confirmationId })
    if (result.result === 'placed') { reply('Your order from ' + result.order.restaurant_name + ' is placed. It arrives in about ' + result.order.eta_minutes + ' minutes.'); ordered(result.order); return }
    say(el('div', { class: 'ticket' }, el('h3', {}, 'This is a large order'), el('p', {}, rupees(total) + ' is above ₹2,000, so please confirm once more. Nothing has been placed yet.'),
      el('div', { class: 'acts' }, el('button', { class: 'btn go', type: 'button', onclick: () => placeOrder(result.confirmation_id, total) }, 'Yes, place it'),
        el('button', { class: 'btn', type: 'button', onclick: closeTickets }, 'Not now'))))
  } catch (error) { toast(error.message) }
}
function ticket(p, onYes) {
  return el('div', { class: 'ticket' }, el('h3', {}, 'Order preview from ' + p.cart.restaurant_name),
    ...p.cart.items.map(i => row(i.quantity + ' × ' + i.name, rupees(i.line_total))), row('Total', rupees(p.cart.total), 'total'),
    el('p', { class: 'muted small' }, 'To ' + p.delivery_address + ', in about ' + p.cart.eta_minutes + ' minutes'),
    ...p.warnings.map(w => el('p', { class: 'warn' }, w.replace("the user's", 'your').replace('the user must', 'you will'))),
    el('div', { class: 'acts' }, el('button', { class: 'btn go', type: 'button', onclick: onYes }, 'Yes, order it'),
      el('button', { class: 'btn', type: 'button', onclick: () => { $('text').placeholder = 'For example: make it two'; $('text').focus() } }, 'Change something')))
}
function closeTickets() { document.querySelectorAll('.ticket .acts').forEach(a => a.remove()) }

/* ---------- orders and live tracking ---------- */
const STEPS = { PLACED: 'Placed', ACCEPTED: 'Accepted', PREPARING: 'Preparing', OUT_FOR_DELIVERY: 'Out for delivery', DELIVERED: 'Delivered' }
const stateName = s => STEPS[s] || 'Cancelled'
const orderName = o => o.items[0].name + (o.items.length > 1 ? ' and ' + (o.items.length - 1) + ' more' : '')

function ordered(order) { cart = EMPTY; drawCart(); updateOrder(order); follow(order) }
function updateOrder(order) {
  const i = orders.findIndex(o => o.order_id === order.order_id)
  if (i < 0) orders.unshift(order); else orders[i] = order
  drawTracking()
  if (page()[0] === 'orders') drawOrders()
}
async function follow(order) {
  if (following.has(order.order_id) || finished(order)) return
  const controller = new AbortController()
  following.set(order.order_id, controller)
  let status = order.status
  while (!controller.signal.aborted && !(status === 'DELIVERED' || status === 'CANCELLED')) {
    try {
      await stream('GET', '/api/orders/' + order.order_id + '/events', null, e => {
        updateOrder(e.order)
        if (e.order.status !== status) { status = e.order.status; notice(e.order.restaurant_name + ': ' + stateName(status).toLowerCase()) }
      }, controller.signal)
    } catch { /* the connection dropped, so connect again below */ }
    if (!controller.signal.aborted) await new Promise(r => setTimeout(r, 3000))
  }
  following.delete(order.order_id)
}
function drawTracking() {
  const active = orders.filter(o => !finished(o)), latest = active[0] || orders[0]
  $('orderCount').hidden = !active.length
  $('orderCount').textContent = String(active.length)
  $('past').hidden = !orders.length
  $('pastList').replaceChildren(...orders.slice(0, 8).map(o => el('button', { class: finished(o) ? '' : 'live', type: 'button', onclick: () => go('orders') }, orderName(o))))
  $('track').hidden = !latest
  if (!latest) return
  const at = Object.keys(STEPS).indexOf(latest.status)
  $('track').replaceChildren(...[el('h2', {}, finished(latest) ? 'Last order' : 'On its way'), el('p', { class: 'muted small' }, orderName(latest) + ' from ' + latest.restaurant_name),
    latest.status === 'CANCELLED' ? el('p', { class: 'bad', style: 'margin-top:10px' }, 'Cancelled') : el('ul', { class: 'steps' }, ...Object.values(STEPS).map((name, i) => el('li', { class: i <= at ? 'done' : '' }, name))),
    finished(latest) ? null : el('p', { class: 'muted small' }, 'About ' + latest.minutes_remaining + ' minutes left'),
    latest.can_cancel ? el('button', { class: 'btn slim', type: 'button', style: 'margin-top:12px', onclick: e => cancel(latest, e.target) }, 'Cancel order') : null].filter(Boolean))
}
async function cancel(order, button) {
  button.disabled = true
  try { updateOrder(await api('POST', '/api/orders/' + order.order_id + '/cancel')); toast('Order cancelled') }
  catch (error) { toast(error.message); refreshOrders() }
}
async function orderAgain(order) {
  let added = 0
  for (const item of order.items) {
    if (await addDish(item.dish_id, item.quantity, true)) added++; else break
  }
  if (added === order.items.length) { toast('Added to your cart'); $('app').classList.add('show-basket') }
}
async function refreshOrders() {
  try { orders = await api('GET', '/api/orders'); drawTracking(); if (page()[0] === 'orders') drawOrders() } catch (error) { toast(error.message) }
}
function drawOrders() {
  if (!orders.length) { $('orders').replaceChildren(el('div', { class: 'empty' }, el('p', {}, 'Your orders will show up here.'), el('button', { class: 'btn go', type: 'button', onclick: () => go('explore') }, 'Find something to eat'))); return }
  $('orders').replaceChildren(...orders.map(o => el('article', { class: 'order' },
    el('div', { class: 'row' }, el('h3', {}, o.restaurant_name), el('span', { class: 'state ' + o.status }, stateName(o.status) + (finished(o) ? '' : ', ' + o.minutes_remaining + ' min left'))),
    ...o.items.map(i => row(i.quantity + ' × ' + i.name, rupees(i.line_total), 'muted')), row('Total', rupees(o.total)),
    el('div', { class: 'acts' }, el('button', { class: 'btn slim', type: 'button', onclick: () => orderAgain(o) }, 'Order again'),
      o.can_cancel ? el('button', { class: 'btn slim', type: 'button', onclick: e => cancel(o, e.target) }, 'Cancel order') : null))))
}

/* ---------- explore and menu ---------- */
const CUISINES = ['All', 'Biryani', 'South Indian', 'North Indian', 'Street Food', 'Chinese', 'Seafood', 'Healthy', 'Desserts']
const LIMITS = { 'Under ₹200': { max_price: 200 }, 'Within 30 minutes': { max_eta_minutes: 30 }, 'Spicy': { min_spice: 3 }, 'Rated 4 and up': { min_rating: 4 } }
let cuisine = 'All', exploreCall = 0
const limitsOn = new Set()
const toggle = (label, isOn, onclick) => el('button', { class: 'chip', type: 'button', 'aria-pressed': String(isOn), onclick }, label)
function drawFilters() {
  $('cuisines').replaceChildren(...CUISINES.map(c => toggle(c, c === cuisine, () => { cuisine = c; explore() })))
  $('limits').replaceChildren(...Object.keys(LIMITS).map(l => toggle(l, limitsOn.has(l), () => { limitsOn.has(l) ? limitsOn.delete(l) : limitsOn.add(l); explore() })))
}
async function explore() {
  drawFilters()
  const call = ++exploreCall, query = $('query').value.trim(), params = new URLSearchParams({ query, sort_by: $('sort').value, limit: 20 })
  if (cuisine !== 'All') params.set('cuisine', cuisine)
  limitsOn.forEach(l => Object.entries(LIMITS[l]).forEach(([k, v]) => params.set(k, v)))
  try {
    const found = await api('GET', '/api/search?' + params)
    if (call !== exploreCall) return  // a newer search is on its way
    const list = found.restaurants.length ? found.restaurants : found.suggestions
    const heading = found.restaurants.length ? null : found.hidden_for_diet_or_allergy ? 'Every match conflicts with your diet or allergies.' : 'Nothing matches in ' + me.city + '. Try removing a filter.'
    $('places').replaceChildren(...[heading && el('p', { class: 'muted', style: 'margin-bottom:16px' }, heading + (list.length ? ' These are safe for you:' : '')),
      el('div', { class: 'places' }, ...list.map(r => el('button', { class: 'card', type: 'button', 'aria-label': 'Open the menu of ' + r.name, onclick: () => go('menu/' + r.restaurant_id) },
        art(r.top_dishes[0].name), el('span', { class: 'info' }, el('strong', {}, r.name),
          el('span', {}, el('span', { class: 'star', style: 'display:inline' }, '★ '), r.rating + '  ' + r.cuisine),
          el('span', {}, query || limitsOn.size ? r.matching_dish_count + (r.matching_dish_count === 1 ? ' matching dish' : ' matching dishes') : r.distance_km + ' km away')))))].filter(Boolean))
  } catch (error) { if (call === exploreCall) $('places').replaceChildren(el('p', { class: 'bad' }, error.message)) }
}
let typing
$('query').oninput = () => { clearTimeout(typing); typing = setTimeout(explore, 300) }
$('sort').onchange = explore
$('exploreForm').onsubmit = e => { e.preventDefault(); clearTimeout(typing); explore() }

async function openMenu(id) {
  $('menu').replaceChildren(el('p', { class: 'muted' }, 'Loading the menu'))
  try {
    const { restaurant: r, dishes } = await api('GET', '/api/restaurants/' + encodeURIComponent(id || '') + '/menu')
    if (page()[1] !== id) return
    setTitle(r.name, '★ ' + r.rating + '  ' + r.cuisine + ', ' + r.distance_km + ' km')
    $('menu').replaceChildren(...[r.is_open ? null : el('p', { class: 'warn' }, 'This restaurant is closed right now.'),
      ...dishes.map(d => el('article', { class: 'dish' + (d.allowed ? '' : ' off') }, art(d.name),
        el('div', {}, el('h3', {}, vegMark(d.veg_type), d.name),
          el('p', { class: 'muted small' }, rupees(d.price) + ', spice ' + d.spice_level + ' of 5, rated ' + d.rating + ', about ' + d.eta_minutes + ' min'),
          d.blocked_reason && el('p', { class: 'bad' }, d.blocked_reason.split(': ').slice(1).join(': '))),
        el('button', { class: 'btn slim', type: 'button', disabled: !d.allowed || !r.is_open, 'aria-label': 'Add ' + d.name, onclick: () => addDish(d.dish_id) }, 'Add')))].filter(Boolean))
  } catch (error) { $('menu').replaceChildren(el('div', { class: 'empty' }, el('p', {}, error.message), el('button', { class: 'btn', type: 'button', onclick: () => go('explore') }, 'Back to Explore'))) }
}

/* ---------- chat ---------- */
function say(node) { $('log').querySelector('.hello')?.remove(); $('log').append(node); $('log').scrollTop = $('log').scrollHeight; return node }
const notice = text => say(el('p', { class: 'notice' }, text))
const mine = text => say(el('div', { class: 'said' }, el('p', {}, text), el('span', { class: 'avatar', 'aria-hidden': 'true' }, $('avatar').textContent)))
const clean = text => text.replace(/\*\*/g, '')
function reply(text) { const node = say(el('p', { class: 'reply' }, clean(text))); say(replyTools(clean(text))); return node }
function replyTools(text) {
  const button = (name, label, onclick) => { const b = el('button', { type: 'button', onclick }, label); b.insertAdjacentHTML('afterbegin', icon(name)); return b }
  return el('div', { class: 'tools' }, button('copy', 'Copy', () => navigator.clipboard.writeText(text).then(() => toast('Copied'), () => toast('Copying is blocked in this browser'))),
    window.speechSynthesis ? button('sound', 'Listen', () => speak(text)) : null)
}
function setChatTitle(text) { chatTitle = text ? (text.length > 46 ? text.slice(0, 45) + '…' : text) : 'New order'; if (!TITLES[page()[0]]) setTitle(chatTitle, describeMe()) }

async function send(text) {
  text = text.trim()
  if (!text) return
  if (busy) { toast('Genie is still answering'); return }
  if (page()[0] && page()[0] !== 'chat') go('chat')
  busy = true
  closeTickets()
  if (chatTitle === 'New order') setChatTitle(text)
  $('text').value = ''; drawSend(); mine(text)
  let bubble = null, trace = null, cards = null, spoken = ''
  let waiting = say(el('p', { class: 'muted wait' }, 'Genie is thinking'))
  const settle = () => { waiting?.remove(); waiting = null }
  try {
    await stream('POST', '/api/chat', { message: text }, e => {
      if (e.type === 'text') {
        if (!bubble && !e.text.trim()) return
        settle()
        bubble = bubble || say(el('p', { class: 'reply' }))
        spoken += e.text
        bubble.textContent = clean(bubble.textContent + e.text)
        $('log').scrollTop = $('log').scrollHeight
      } else if (e.type === 'tool_call') {
        bubble = null
        if (!trace) { trace = el('div', { class: 'trace', 'aria-label': 'What Genie did' }, el('ol')); if (waiting) waiting.before(trace); else say(trace) }
        const args = Object.entries(e.args).map(([k, v]) => k + ': ' + (Array.isArray(v) ? v.join(', ') : v)).join(', ')
        trace.firstChild.append(el('li', {}, el('b', {}, e.name), '(', el('i', {}, args), ')'))
      } else if (e.type === 'tool_result') {
        trace?.firstChild.lastChild?.append(el('span', { class: e.ok ? '' : 'no' }, ' → ' + (e.ok ? e.summary : e.summary.split(': ').slice(1).join(': ') || e.summary)))
      } else if (e.type === 'options') {
        const next = el('div', {}, el('p', { class: 'muted small', style: 'margin-bottom:8px' }, 'Dishes that suit you. Tap one to add it.'), el('div', { class: 'cards' }, ...e.dishes.map((d, i) => dishCard(i + 1, d, d.restaurant))))
        if (cards) cards.replaceWith(next); else if (waiting) waiting.before(next); else say(next)
        cards = next
      } else if (e.type === 'cart') { cart = e.cart; drawCart() }
      else if (e.type === 'preview') { settle(); bubble = null; closeTickets(); cart = e.preview.cart; drawCart(); say(ticket(e.preview, () => send('Yes'))) }
      else if (e.type === 'order') ordered(e.order)
      else if (e.type === 'error') { settle(); retry(e.message, text) }
      if (waiting) $('log').scrollTop = $('log').scrollHeight
    })
    if (spoken.trim()) { say(replyTools(clean(spoken.trim()))); if (aloud) speak(spoken) }
  } catch (error) { if (me) { retry(error.message, text); api('GET', '/api/cart').then(c => { cart = c; drawCart() }).catch(() => {}) } }
  settle()
  busy = false
  if (matchMedia('(min-width: 781px)').matches) $('text').focus()
}
function retry(message, text) { say(el('p', { class: 'notice' }, message, el('button', { type: 'button', onclick: e => { e.target.parentNode.remove(); send(text) } }, 'Try again'))) }

async function hello() {
  const hour = new Date().getHours(), part = hour < 5 ? 'Up late' : hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening'
  const cards = el('div', { class: 'cards' })
  say(el('div', { class: 'hello' }, el('h2', {}, part + ', ' + me.name.split(' ')[0] + '. What are you craving?'),
    el('p', {}, 'Tap a dish to add it, or just tell Genie. Everything shown fits your diet and allergies.'), cards))
  $('log').scrollTop = 0
  try { const top = await api('GET', '/api/search?sort_by=rating&limit=20'); cards.append(...variety(top.restaurants).map(([d, r], i) => dishCard(i + 1, d, r))) } catch { /* the chat works without them */ }
}
$('newChat').onclick = async () => {
  if (busy) { toast('Genie is still answering'); return }
  try { await api('DELETE', '/api/chat'); $('log').replaceChildren(); setChatTitle(''); go('chat'); hello() } catch (error) { toast(error.message) }
}
const CHIPS = { 'Something spicy': 'Something spicy', 'Under ₹200': 'Something under ₹200', 'In 30 minutes': 'Something that arrives in 30 minutes', 'Meetha': 'Kuch meetha chahiye', 'My usual': 'What is my usual?' }
$('chips').append(...Object.entries(CHIPS).map(([label, text]) => el('button', { class: 'chip', type: 'button', onclick: () => send(text) }, label)))
$('compose').onsubmit = e => { e.preventDefault(); send($('text').value) }

/* ---------- voice, using the browser's own speech tools ---------- */
const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition
let aloud = save.get('twiggy-aloud') === 'yes', listening = null
function setAloud(on) { aloud = on; save.set('twiggy-aloud', on ? 'yes' : null); $('aloud').setAttribute('aria-pressed', String(on)); if (!on) window.speechSynthesis?.cancel() }
function speak(text) {
  if (!window.speechSynthesis) return
  speechSynthesis.cancel()
  const speech = new SpeechSynthesisUtterance(clean(text).replace(/₹\s?([\d,]+)/g, '$1 rupees'))
  speech.lang = 'en-IN'
  speechSynthesis.speak(speech)
}
$('aloud').hidden = !window.speechSynthesis
$('aloud').onclick = () => { setAloud(!aloud); toast(aloud ? 'Genie will read replies aloud' : 'Reading aloud is off') }
setAloud(aloud)

// One round button: a microphone while the box is empty, a send arrow once there is text.
function drawSend() {
  const typed = $('text').value.trim() || !Recognition
  $('send').innerHTML = icon(listening ? 'close' : typed ? 'send' : 'mic')
  $('send').setAttribute('aria-label', listening ? 'Stop listening' : typed ? 'Send' : 'Speak')
  $('send').classList.toggle('on', Boolean(listening))
}
$('text').oninput = drawSend
$('send').onclick = () => { if (listening) listening.stop(); else if ($('text').value.trim() || !Recognition) send($('text').value); else listen() }
function listen() {
  if (busy) { toast('Genie is still answering'); return }
  window.speechSynthesis?.cancel()
  let heard = ''
  listening = new Recognition()
  listening.lang = 'en-IN'
  listening.interimResults = true
  listening.onresult = e => { const text = [...e.results].map(r => r[0].transcript).join(''); $('text').value = text; if (e.results[e.results.length - 1].isFinal) heard = text }
  listening.onerror = e => { if (e.error === 'not-allowed') toast('Allow the microphone to use voice'); else if (!['aborted', 'no-speech'].includes(e.error)) toast('Voice is not available here. Try Chrome or Edge.') }
  listening.onend = () => { listening = null; drawSend(); if (heard) { if (!aloud) setAloud(true); send(heard) } }
  $('text').value = ''
  try { listening.start() } catch { listening = null }
  drawSend()
}
drawSend()

/* ---------- start ---------- */
function show(id) { for (const name of ['boot', 'auth', 'app']) $(name).hidden = name !== id }
async function start() {
  const [profile, basket, messages, past] = await Promise.all([api('GET', '/api/me'), api('GET', '/api/cart'), api('GET', '/api/chat'), api('GET', '/api/orders')])
  me = profile; cart = basket; orders = past; chatTitle = 'New order'
  show('app')
  drawMe(); drawCart(); drawTracking()
  $('log').replaceChildren()
  const first = messages.find(m => m.role === 'user')
  if (first) setChatTitle(first.content)
  messages.forEach(m => m.role === 'user' ? mine(m.content) : say(el('p', { class: 'reply' }, clean(m.content))))
  if (!messages.length) hello()
  orders.filter(o => !finished(o)).slice(0, 3).forEach(follow)
  showPage()
}
async function boot() {
  $('bootRetry').hidden = true
  $('bootText').textContent = 'Loading Twiggy Genie'
  if (!token) { drawAuth(); show('auth'); return }
  try { await start() } catch (error) { if (token) { $('bootText').textContent = error.message; $('bootRetry').hidden = false } }
}
$('bootRetry').onclick = boot
$('fan').append(...['Mysore Masala Dosa', 'Hyderabadi Chicken Biryani', 'Gulab Jamun', 'Chilli Paneer', 'Pani Puri'].map((name, i) =>
  el('div', { class: 'card' }, art(name), el('span', { class: 'num' }, String(i + 1)), el('span', { class: 'info' }, el('strong', {}, name)))))
boot()
