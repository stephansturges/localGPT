import {btn, node, row} from './view.js'
import {chatTitle} from './brand.js'
import {createElement, Pin, PinOff, Pencil} from 'lucide'

const base = '/api/v1/chats/'
const valid = id => typeof id === 'string' && /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(id)
const glyph = shape => createElement(shape, {width:17, height:17, 'stroke-width':1.8, 'aria-hidden':true})
const nameOf = entry => typeof entry.title === 'string' && entry.title.trim() ? entry.title : 'Untitled'

function dateGroup(seconds) {
  const d = new Date(Number(seconds) * 1000)
  if (!Number.isFinite(d.getTime())) return 'Earlier'
  const today = new Date()
  const day = date => Date.UTC(date.getFullYear(), date.getMonth(), date.getDate())
  const age = (day(today) - day(d)) / 86400000
  if (age <= 0) return 'Today'
  if (age === 1) return 'Yesterday'
  if (age < 7) return 'Previous 7 days'
  return d.toLocaleDateString(undefined, {month:'long', year:'numeric'})
}

export function mountHistory({list, find, chat, api, post, navigate}) {
  const dialog = list.closest('dialog')
  const lifetime = new AbortController()
  const listeners = {signal:lifetime.signal}
  const seen = new Set()
  let controller, timer, menu, pins, group, query = '', page = 0
  const alive = () => list.isConnected && !lifetime.signal.aborted
  const status = node('div', 'history-status')
  status.setAttribute('role','status')
  const open = active => alive() && menu === active && active.box.isConnected
  list.classList.add('history-list')

  function dismiss(focus = false) {
    if (!menu) return
    const {box, trigger, request} = menu
    menu = null
    request.abort()
    box.remove()
    trigger.setAttribute('aria-expanded','false')
    trigger.removeAttribute('aria-controls')
    if (focus) trigger.focus({preventScroll:true})
  }
  dialog.addEventListener('close', () => {
    lifetime.abort()
    controller?.abort()
    clearTimeout(timer)
    dismiss()
  }, {once:true})
  dialog.addEventListener('click', e => {
    if (menu && !e.composedPath().includes(menu.box) && !e.composedPath().includes(menu.trigger)) dismiss()
  }, listeners)
  dialog.addEventListener('keydown', e => {
    if (menu && e.key === 'Escape' && !e.isComposing) {
      e.preventDefault()
      e.stopPropagation()
      dismiss(true)
    }
  }, listeners)

  function options(entry, card, title, trigger) {
    if (menu?.trigger === trigger) return dismiss(true)
    dismiss()
    const box = node('div', 'history-actions')
    box.id = 'history-actions'
    box.setAttribute('role', 'group')
    box.setAttribute('aria-label', 'Chat actions')
    const action = menu = {box, trigger, request:new AbortController()}
    trigger.setAttribute('aria-expanded','true')
    trigger.setAttribute('aria-controls',box.id)
    card.append(box)
    const endpoint = base + entry.id
    const feedback = node('div', 'history-feedback')
    feedback.setAttribute('role','status')
    function reveal() {
      requestAnimationFrame(() => { if (open(action)) box.scrollIntoView({block:'nearest'}) })
    }
    function pending(message) {
      feedback.textContent = message
      for (const control of box.querySelectorAll('button, input')) control.disabled = true
    }
    function failed(message) {
      if (!open(action)) return
      box.replaceChildren(feedback, btn('Dismiss','close',() => dismiss(true)))
      feedback.textContent = message
      reveal()
    }
    function rename() {
      const field = node('input')
      field.type = 'text'
      field.value = nameOf(entry)
      field.setAttribute('aria-label','Chat title')
      field.enterKeyHint = 'done'
      const form = node('form','history-edit')
      const cancel = btn('Cancel',null,() => dismiss(true),'history-cancel')
      cancel.textContent = 'Cancel'
      const save = btn('Save',null,null,'history-save')
      save.textContent = 'Save'
      save.type = 'submit'
      const validate = () => {
        save.disabled = !field.value.trim() || field.value.trim() === nameOf(entry)
      }
      field.oninput = validate
      validate()
      form.onsubmit = async event => {
        event.preventDefault()
        if (save.disabled || !open(action)) return
        const value = field.value.trim()
        pending('Saving…')
        try {
          const saved = await post(endpoint, {chat:{title:value}})
          if (!alive()) return
          if ((saved?.id && saved.id !== entry.id) || saved?.title !== value) throw Error()
          entry.title = value
          if (pins?.has(entry.id)) pins.set(entry.id,{...pins.get(entry.id), title:value})
          title.querySelector('.itemText').textContent = value
          title.title = value
          title.setAttribute('aria-label',value)
          if (chat === entry.id) document.title = chatTitle(value)
          if (open(action)) dismiss(true)
        } catch {
          failed('Could not confirm the new title. Reopen history to check.')
        }
      }
      form.append(field, cancel, save, feedback)
      box.replaceChildren(form)
      field.focus()
      field.select()
      reveal()
    }
    const edit = btn('Rename',null,rename,'history-action')
    edit.append(glyph(Pencil),'Rename')
    const pin = btn('Pin chat',null,toggle,'history-action')
    const isPinned = pins?.has(entry.id) ?? !!entry.pinned
    const verb = isPinned ? 'Unpin chat' : 'Pin chat'
    pin.title = verb
    pin.setAttribute('aria-label',verb)
    pin.append(glyph(isPinned ? PinOff : Pin),verb)
    async function toggle() {
      if (pin.disabled || !open(action)) return
      pending('Checking…')
      try {
        // The API toggles. Never replay a stale action or retry a write.
        const current = await api(endpoint + '/pinned', {signal:action.request.signal})
        if (!open(action)) return
        if (![null,true,false].includes(current) || !!current !== isPinned) {
          dismiss()
          pins = null
          return load(true)
        }
        const updated = await post(endpoint + '/pin', {})
        if (!alive()) return
        if ((updated?.id && updated.id !== entry.id) || updated?.pinned !== !isPinned) throw Error()
        pins = null
        if (open(action)) dismiss()
        load(true)
      } catch {
        failed('Could not confirm the pin change. Reopen history to check.')
      }
    }
    box.append(pin, edit, feedback)
    reveal()
  }

  function appendRows(target, entries, pinnedSection = false) {
    for (const raw of entries) {
      if (!valid(raw?.id) || seen.has(raw.id)) continue
      seen.add(raw.id)
      const entry = {id:raw.id, title:nameOf(raw), pinned:raw.pinned}
      const heading = pinnedSection ? 'Pinned' : query ? 'Search results' : dateGroup(raw.updated_at)
      if (group !== heading) {
        const label = node('h3','history-heading',heading)
        if (pinnedSection) label.prepend(glyph(Pin))
        target.append(label)
        group = heading
      }
      const card = node('div', 'history-row')
      const title = row(entry.title,null,() => navigate(entry.id))
      title.id = 'history-' + entry.id
      title.querySelector('.itemText').dir = 'auto'
      if (query && pins?.has(entry.id)) title.prepend(glyph(Pin))
      if (chat === entry.id) {
        title.setAttribute('aria-current','page')
        card.classList.add('history-active')
      }
      const trigger = btn('Chat options','more',() => options(entry, card, title, trigger),'history-more')
      trigger.setAttribute('aria-expanded','false')
      trigger.setAttribute('aria-describedby',title.id)
      card.append(title, trigger)
      target.append(card)
    }
  }

  async function load(reset) {
    if (!alive()) return
    clearTimeout(timer)
    controller?.abort()
    const {signal} = controller = new AbortController()
    dismiss()
    if (reset) {
      seen.clear()
      group = ''
      page = 0
      list.replaceChildren(status)
      list.scrollTop = 0
    }
    status.textContent = 'Loading chats…'
    const path = query ? 'search?text=' + encodeURIComponent(query) + '&' : 'list?include_pinned=true&include_folders=true&'
    try {
      const [rows, pinned] = await Promise.all([
        api(base + path + 'page=' + (page + 1), {signal}),
        pins ? null : api(base + 'pinned', {signal}).catch(() => null)
      ])
      if (signal.aborted || !alive()) return
      if (!Array.isArray(rows)) throw Error()
      if (Array.isArray(pinned)) pins = new Map(pinned.filter(e => valid(e?.id)).map(e => [e.id,e]))
      const batch = document.createDocumentFragment()
      if (reset && !query && pins) appendRows(batch,pins.values(),true)
      appendRows(batch,rows)
      list.insertBefore(batch,status)
      page++
      if (!seen.size) status.textContent = query ? 'No matching chats.' : 'Your saved chats will appear here.'
      else status.replaceChildren()
      if (rows.length >= 60) {
        const more = node('button','textBtn',query ? 'More results' : 'Older chats')
        more.type = 'button'
        more.onclick = () => load(false)
        status.append(more)
      }
    } catch {
      if (signal.aborted || !alive()) return
      const retry = node('button','textBtn','Reload history')
      retry.type = 'button'
      retry.onclick = () => load(reset)
      status.replaceChildren(retry)
    }
  }

  function search(event) {
    if (event.isComposing || !alive()) return
    const next = find.value.trim()
    if (next === query) return
    clearTimeout(timer)
    query = next
    controller?.abort()
    dismiss()
    list.replaceChildren(status)
    status.textContent = 'Loading chats…'
    timer = setTimeout(() => load(true), next ? 180 : 0)
  }
  find.addEventListener('input',search,listeners)
  find.addEventListener('compositionend',search,listeners)
  load(true)
}
