<template>
  <div class="week" aria-hidden="true">
    <span v-for="d in '월화수목금토일'" :key="d">{{ d }}</span>
    <i v-for="(color, i) in 'bba__cc__abbba_c_c__a'" :key="i" :class="color"></i>
  </div>
</template>
<style scoped>
.week {
  box-sizing: border-box;
  display: grid;
  grid-template-columns: repeat(7, 1fr);
  gap: 6px;
  width: min(344px, 100%);
  color: #d3e5ff;
  text-align: center;
  font-size: 12px;
  font-weight: 600;
  border: 1px solid #b4d0ff45;
  background: #c7e1fd0f;
  border-radius: 16px;
  padding: 15px 18px 18px;
  box-shadow: 0 12px 40px #00194226;
}
i {
  background: #d6e5fe18;
  border-radius: 5px;
  aspect-ratio: 1.45;
}
.a {
  background: #5793ff;
}
.b {
  background: #75def1;
}
.c {
  background: #b5caff;
}
</style>
