<template>
  <section class="page lab-page">
    <header class="page-head">
      <div>
        <h2>实验室送检工作台</h2>
        <p class="page-desc">核对今天唯一的名额：是仍为补证中的待办留用，还是已被有效资料齐全的申请实际送检。</p>
      </div>
      <div class="page-actions">
        <button class="btn" data-testid="lab-refresh" type="button" @click="reload">刷新</button>
        <a class="btn" href="#/genetic_sample-todos">送检待办</a>
      </div>
    </header>

    <p v-if="errorMessage" class="error-text" data-testid="lab-error">{{ errorMessage }}</p>

    <article class="quota-banner" data-testid="lab-quota" :data-state="quota?.state">
      <div class="quota-head">
        <strong>今日实验室送检名额</strong>
        <span class="quota-state" :class="quotaClass" data-testid="lab-quota-state">{{ quota?.state || '读取中' }}</span>
        <span class="quota-date">{{ quota?.date }}</span>
      </div>
      <p class="quota-note" data-testid="lab-quota-note">{{ quota?.note || '正在读取今日名额…' }}</p>
      <p class="quota-meta">
        容量 {{ quota?.capacity }} · 已实际使用 {{ quota?.used }} · 剩余 {{ quota?.remaining }}
      </p>
    </article>

    <div class="table-scroll">
      <table class="data-table" data-testid="lab-holders">
        <thead>
          <tr>
            <th>样本编号</th>
            <th>来源个体</th>
            <th>名额占用</th>
            <th>补证请求</th>
            <th>经手班</th>
            <th>送检凭据</th>
            <th>核对</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="holder in quota?.holders || []" :key="holder.id" :data-testid="`holder-${holder.样本编号}`">
            <td>{{ holder.样本编号 }}</td>
            <td>{{ holder.来源个体 }}</td>
            <td>{{ holder.名额占用 }}</td>
            <td>{{ holder.补证请求 || '—' }}</td>
            <td>{{ holder.交接班次 || '—' }}</td>
            <td>{{ holder.送检凭据 || '—' }}</td>
            <td>
              <button class="link" type="button" :data-testid="`lab-send-${holder.样本编号}`" @click="send(holder)">
                {{ holder.名额占用 === '实际送检' ? '重复送检核对' : '确认送检' }}
              </button>
            </td>
          </tr>
          <tr v-if="!(quota?.holders || []).length">
            <td colspan="7" class="empty-state">今天没有占用或留用名额的申请</td>
          </tr>
        </tbody>
      </table>
    </div>

    <section class="explain">
      <h3>核对口径</h3>
      <ul>
        <li>补证留用：尚无有效采集凭据的待办可以先把名额留着，但还不能把样本送到实验室。</li>
        <li>实际送检：只有采集方法、采集日期、采集人齐全、来源个体与救护交接一致的申请才会真正占用名额。</li>
        <li>若名额已被实际送检使用，补齐另一只动物的凭据也不能再用同一天同一名额，需从原申请顺延。</li>
        <li>同一次申请重复到达只返回原有送检凭据，不重复生成。</li>
      </ul>
    </section>

    <p v-if="lastMessage" class="result-message" data-testid="lab-result">{{ lastMessage }}</p>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { loadLabQuota, runAction } from '@/api/backend-service'
import type { LabQuota } from '@/api/backend-service'

const quota = ref<LabQuota | null>(null)
const errorMessage = ref('')
const lastMessage = ref('')

const quotaClass = computed(() => {
  const state = quota.value?.state
  if (state === '已实际使用') return 'quota-used'
  if (state === '为补证留用') return 'quota-reserved'
  return 'quota-free'
})

async function reload() {
  errorMessage.value = ''
  try {
    quota.value = await loadLabQuota()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '今日名额读取失败'
  }
}

async function send(holder: LabQuota['holders'][number]) {
  errorMessage.value = ''
  try {
    const result = await runAction('genetic_sample', holder.id, '送检分析')
    lastMessage.value = result.message
    if (!result.ok) errorMessage.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '送检核对失败'
  }
}

onMounted(reload)
</script>

<style scoped>
.quota-banner {
  background: #fff;
  border: 1px solid #cfdbd5;
  border-left: 4px solid #94a3b8;
  border-radius: 8px;
  padding: 14px 18px;
  margin-bottom: 14px;
}
.quota-banner[data-state='为补证留用'] { border-left-color: #f59e0b; }
.quota-banner[data-state='已实际使用'] { border-left-color: #22c55e; }
.quota-head { display: flex; gap: 10px; align-items: center; }
.quota-state { font-size: 12px; padding: 2px 8px; border-radius: 10px; background: #f1f5f9; }
.quota-state.quota-used { background: #dcfce7; color: #166534; }
.quota-state.quota-reserved { background: #fef3c7; color: #92400e; }
.quota-date { color: #50665e; font-size: 12px; }
.quota-note { margin: 8px 0 4px; font-size: 14px; }
.quota-meta { margin: 0; font-size: 12px; color: #50665e; }
.explain { background: #fff; border: 1px solid #cfdbd5; border-radius: 8px; padding: 12px 18px; margin-top: 16px; }
.explain h3 { margin: 0 0 8px; font-size: 14px; }
.explain ul { margin: 0; padding-left: 18px; font-size: 13px; color: #50665e; line-height: 1.7; }
.result-message { margin-top: 10px; font-size: 13px; color: #175849; }
</style>
