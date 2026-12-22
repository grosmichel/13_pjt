<script setup>
defineProps({ name: { type: String, required: true }, size: { type: Number, default: 19 } })
const paths = {
  home: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  calendar:
    'M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2ZM7 3v4m10-4v4M3 10h18M8 14h2m4 0h2m-8 3h2',
  users:
    'M15 21v-2a5 5 0 0 0-5-5H7a5 5 0 0 0-5 5v2M13 7.5a4.5 4.5 0 1 1-9 0 4.5 4.5 0 0 1 9 0ZM17 4a4 4 0 0 1 0 7m0 4q5 1 5 6',
  clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 7v5l3.5 2',
  bars: 'M3 21h18 M5 17v-6h3v6zM11 17V4h3v13zM17 17V8h3v9z',
  edit: 'M15 5l4 4M4 16l-1 5 5-1L21 7l-4-4zM13 21h8',
  leave: 'M3 13a9 9 0 1 1 18 0H3zM12 13v5a2.5 2.5 0 0 1-5 0M12 2v2m0 0Q8 7 8 13m4-9q4 3 4 9',
  adjust: 'M3 7h13m0-4 5 4-5 4V7M21 17H8m0-4-5 4 5 4v-4',
  policy: 'M5 3h10l4 4v14H5z M14 3v5h5M9 12h6m-6 4h5',
  books: 'M4 4h4v16H4zM11 4v16M14 5l4-1 3 15-4 1z',
  chat: 'M3 6q0-2 2-2h14q2 0 2 2v10q0 2-2 2H9l-6 4zM8 9h8m-8 4h5',
  site: 'M2 21h20 M5 21V3h10v18M15 9h5v12M9 7h2m-2 4h2m-2 4h2',
  exit: 'M10 3H4v18h6m-1-9h12m-5-5 5 5-5 5',
  down: 'm6 9 6 6 6-6',
  next: 'm9 5 7 7-7 7',
  plus: 'M12 5v14M5 12h14',
  menu: 'M3 6h18M3 12h18M3 18h18',
  close: 'M5 5l14 14M5 19 19 5',
  check: 'M4 12l5 5L20 6',
  info: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 11v5m0-9v.5',
  sun: 'M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1',
  moon: 'M20 15.1A8.5 8.5 0 0 1 8.9 4a8.5 8.5 0 1 0 11.1 11.1Z',
}
</script>
<template>
  <svg
    :width="size"
    :height="size"
    viewBox="0 0 24 24"
    aria-hidden="true"
    fill="none"
    stroke="currentColor"
    stroke-width="1.8"
    stroke-linecap="round"
    stroke-linejoin="round"
  >
    <path :d="paths[name]" />
  </svg>
</template>
<style scoped>
svg {
  flex: none;
  vertical-align: middle;
}
</style>
