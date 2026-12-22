<script setup>
defineProps({ value: String })
const labels = {
  pending: '대기',
  approved: '승인',
  cancelled: '취소',
  rejected: '거절',
  accepted: '수락',
  draft: '초안',
  confirmed: '확정',
  failed: '실패',
  superseded: '이전 버전',
  proposed: '대안 도착',
  selected: '선택',
  invalidated: '무효',
  finalized: '완료',
  needs_repair: '재조율 필요',
  demo_only: '실험용',
}
</script>
<template>
  <span class="badge" :class="value">{{ labels[value] || value }}</span>
</template>
<style scoped>
.approved,
.confirmed,
.finalized,
.accepted {
  background: var(--green-soft);
  color: var(--green-ink);
}
.rejected,
.failed,
.needs_repair,
.invalidated {
  background: var(--red-soft);
  color: var(--red-ink);
}
.pending,
.demo_only,
.draft {
  background: var(--amber-soft);
  color: var(--amber-ink);
}
</style>
