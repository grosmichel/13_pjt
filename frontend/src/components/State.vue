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
  OPTIMAL: '최적 배정',
  FEASIBLE: '배정 완료',
  INFEASIBLE: '배정 불가',
  UNKNOWN: '판정 보류',
  NOT_RUN: '계산 전',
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
.draft {
  background: var(--raised);
  color: var(--text);
}
</style>
