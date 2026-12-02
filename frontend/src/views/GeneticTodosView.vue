<template>
  <section class="page lab-page">
    <header class="page-head">
      <div>
        <h2>遗传样本 · 送检待办</h2>
        <p class="page-desc">来源未核实或采集凭据缺失的申请先登记送检补证待办；补证请求交给实际经手班，名额按日只有一个。</p>
      </div>
      <div class="page-actions">
        <a class="btn" href="#/genetic_sample">返回遗传样本列表</a>
        <button class="btn" data-testid="todo-refresh" type="button" @click="reload">刷新</button>
      </div>
    </header>

    <p v-if="errorMessage" class="error-text" data-testid="todo-error">{{ errorMessage }}</p>

    <article class="quota-card" data-testid="lab-quota" :data-state="quota?.state">
      <div class="quota-head">
        <strong>实验室送检名额</strong>
        <span class="quota-state" :class="quotaClass">{{ quota?.state || '读取中' }}</span>
      </div>
      <p class="quota-note" data-testid="lab-quota-note">{{ quota?.note || '正在读取今日名额…' }}</p>
      <p class="quota-meta">
        <span>日期：{{ quota?.date }}</span>
        <span>容量：{{ quota?.capacity }}</span>
        <span>已实际使用：{{ quota?.used }}</span>
        <span>剩余：{{ quota?.remaining }}</span>
      </p>
      <ul v-if="quota?.holders.length" class="holder-list">
        <li v-for="holder in quota?.holders" :key="holder.id">
          {{ holder.来源个体 }}（{{ holder.样本编号 }}）{{ holder.名额占用 }}
          {{ holder.补证请求 ? '· ' + holder.补证请求 : '' }}
          {{ holder.送检凭据 ? '· 凭据 ' + holder.送检凭据 : '' }}
        </li>
      </ul>
    </article>

    <div class="table-scroll">
      <table class="data-table" data-testid="todo-table">
        <thead>
          <tr>
            <th>样本编号</th>
            <th>来源个体</th>
            <th>当前状态</th>
            <th>补证请求</th>
            <th>缺哪条采集凭据</th>
            <th>经手班</th>
            <th>名额</th>
            <th>送检安排</th>
            <th>继续办理</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="todo in todos" :key="todo.id" :data-testid="`todo-${todo.id}`" :data-missing="todo.missing.join('、')">
            <td>{{ todo.样本编号 }}</td>
            <td>{{ todo.来源个体 }}</td>
            <td>{{ todo.status }}</td>
            <td>{{ todo.补证请求 || '—' }}</td>
            <td class="missing-cell">
              <span v-for="gap in todo.missing" :key="gap" class="missing-tag">{{ gap }}</span>
              <span v-if="!todo.missing.length" class="no-missing">已齐</span>
            </td>
            <td>{{ todo.交接班次 }}</td>
            <td>{{ todo.名额占用 || '—' }}</td>
            <td>{{ todo.送检安排 || '—' }}</td>
            <td class="row-actions">
              <a v-if="todo.救护记录ID" class="link" :href="`#/rescue_record?rescue=${todo.救护记录ID}`" :data-testid="`handover-link-${todo.id}`">
                救护交接详情
              </a>
              <button v-if="todo.missing.includes('采集人') || todo.missing.includes('采集方法') || todo.missing.includes('采集日期')"
                      class="link" type="button" :data-testid="`evidence-${todo.样本编号}`" @click="openEvidence(todo)">
                补录采集凭据
              </button>
              <button v-if="todo.status === '已入库' || (todo.missing.length === 0 && todo.status !== '已送检')"
                      class="link" type="button" :data-testid="`send-${todo.样本编号}`" @click="send(todo)">
                送检分析
              </button>
              <button v-if="todo.名额占用 === '补证留用'" class="link warn" type="button"
                      :data-testid="`cancel-${todo.样本编号}`" @click="act(todo, '取消送检待办')">
                取消待办
              </button>
            </td>
          </tr>
          <tr v-if="!todos.length">
            <td colspan="9" class="empty-state">暂无送检待办</td>
          </tr>
        </tbody>
      </table>
    </div>

    <p v-if="lastMessage" class="result-message" data-testid="todo-result">{{ lastMessage }}</p>

    <div v-if="evidenceTarget" class="modal-backdrop" data-testid="evidence-modal">
      <form class="modal" @submit.prevent="submitEvidence">
        <h3>为 {{ evidenceTarget.来源个体 }}（{{ evidenceTarget.样本编号 }}）补录采集凭据</h3>
        <p class="modal-hint">只能使用该只动物本次采集的实际记录；缺项：{{ evidenceTarget.missing.join('、') }}</p>
        <label v-for="field in evidenceFields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="evidenceValues[field]" :data-testid="`evidence-input-${field}`" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="evidenceTarget = null">取消</button>
          <button class="btn primary" type="submit" data-testid="evidence-submit">提交补证</button>
        </div>
      </form>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { loadGeneticTodos, runAction } from '@/api/backend-service'
import type { GeneticTodo, LabQuota } from '@/api/backend-service'

const todos = ref<GeneticTodo[]>([])
const quota = ref<LabQuota | null>(null)
const errorMessage = ref('')
const lastMessage = ref('')
const evidenceTarget = ref<GeneticTodo | null>(null)
const evidenceValues = ref<Record<string, string>>({})
const evidenceFields = ['采集方法', '采集日期', '采集人']

const quotaClass = computed(() => {
  const state = quota.value?.state
  if (state === '已实际使用') return 'quota-used'
  if (state === '为补证留用') return 'quota-reserved'
  return 'quota-free'
})

async function reload() {
  errorMessage.value = ''
  try {
    const payload = await loadGeneticTodos()
    todos.value = payload.todos
    quota.value = payload.quota
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '送检待办读取失败'
  }
}

function openEvidence(todo: GeneticTodo) {
  evidenceTarget.value = todo
  evidenceValues.value = Object.fromEntries(evidenceFields.map((field) => [field, '']))
}

async function act(todo: GeneticTodo, action: string, values: Record<string, string> = {}) {
  errorMessage.value = ''
  try {
    const result = await runAction('genetic_sample', todo.id, action, values)
    lastMessage.value = result.message
    if (!result.ok) errorMessage.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '办理失败'
  }
}

async function send(todo: GeneticTodo) {
  await act(todo, '送检分析')
}

async function submitEvidence() {
  if (!evidenceTarget.value) return
  const result = await act(evidenceTarget.value, '补录采集凭据', { ...evidenceValues.value })
  if (!errorMessage.value) evidenceTarget.value = null
  return result
}

onMounted(reload)
</script>

<style scoped>
.quota-card {
  background: #fff;
  border: 1px solid #cfdbd5;
  border-left: 4px solid #94a3b8;
  border-radius: 8px;
  padding: 12px 16px;
  margin-bottom: 14px;
}
.quota-card[data-state='为补证留用'] { border-left-color: #f59e0b; }
.quota-card[data-state='已实际使用'] { border-left-color: #22c55e; }
.quota-head { display: flex; gap: 10px; align-items: center; }
.quota-state { font-size: 12px; padding: 2px 8px; border-radius: 10px; background: #f1f5f9; }
.quota-state.quota-used { background: #dcfce7; color: #166534; }
.quota-state.quota-reserved { background: #fef3c7; color: #92400e; }
.quota-note { margin: 6px 0; font-size: 13px; }
.quota-meta { display: flex; gap: 16px; margin: 0; font-size: 12px; color: #50665e; }
.holder-list { margin: 8px 0 0; padding-left: 18px; font-size: 12px; }
.missing-cell { display: flex; flex-wrap: wrap; gap: 4px; }
.missing-tag { background: #fee2e2; color: #991b1b; border-radius: 8px; padding: 1px 6px; font-size: 12px; }
.no-missing { color: #166534; font-size: 12px; }
.link.warn { color: #b42318; }
.result-message { margin-top: 10px; font-size: 13px; color: #175849; }
.modal-hint { font-size: 12px; color: #b45309; }
</style>
