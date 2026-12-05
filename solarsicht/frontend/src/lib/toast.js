import { reactive } from 'vue'

let sequence = 0
const timers = new Map()

export const toasts = reactive([])

function push(type, message, duration = 4200) {
  const id = ++sequence
  const entry = { id, type, message }
  toasts.push(entry)
  const timer = setTimeout(() => remove(id), duration)
  timers.set(id, timer)
  if (toasts.length > 4) {
    const first = toasts[0]
    if (first) remove(first.id)
  }
  return id
}

export function remove(id) {
  const index = toasts.findIndex((t) => t.id === id)
  if (index !== -1) toasts.splice(index, 1)
  const timer = timers.get(id)
  if (timer) clearTimeout(timer)
  timers.delete(id)
}

export const toast = {
  success: (message) => push('success', message),
  error: (message) => push('error', message, 6000),
  info: (message) => push('info', message),
  remove,
}
