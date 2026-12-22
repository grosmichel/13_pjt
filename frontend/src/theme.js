import { ref, watch } from 'vue'

const key = 'shift-planner-theme'
export const theme = ref('dark')
try {
  if (localStorage.getItem(key) === 'light') theme.value = 'light'
} catch {
  // Storage can be disabled. The theme still works for the current page.
}
watch(theme, (value) => {
  document.documentElement.dataset.theme = value
  try {
    localStorage.setItem(key, value)
  } catch {
    // The current page does not need storage to switch themes.
  }
}, { immediate: true, flush: 'sync' })
