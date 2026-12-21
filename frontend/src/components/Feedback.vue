<script setup>
defineProps({ busy: Boolean, error: String, note: String })
</script>
<template>
  <div v-if="busy || error || note" class="message" :class="{ error }" role="status">
    {{ busy ? '처리 중입니다…' : error || note }}
    <button v-if="error" class="secondary" @click="$router.go(0)">새로고침</button>
  </div>
</template>
