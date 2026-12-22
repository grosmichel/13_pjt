<script setup>
import Icon from './Icon.vue'
import { theme } from '../theme'
</script>

<template>
  <button type="button" class="theme-toggle secondary"
    :aria-label="theme === 'dark' ? '라이트 모드로 전환' : '다크 모드로 전환'"
    :title="theme === 'dark' ? '라이트 모드로 전환' : '다크 모드로 전환'"
    @click="theme = theme === 'dark' ? 'light' : 'dark'">
    <Icon :name="theme === 'dark' ? 'sun' : 'moon'" :size="17" />
  </button>
</template>

<style scoped>
.theme-toggle { flex: none; width: 42px; min-height: 42px; padding: 0; }
</style>
