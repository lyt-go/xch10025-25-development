import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
  values: Record<string, string> = {},
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action, values }),
  })
  return await response.json()
}

export type LabQuota = {
  key: string
  date: string
  capacity: number
  used: number
  remaining: number
  state: string
  note: string
  holders: {
    id: number
    样本编号: string
    来源个体: string
    名额占用: string
    补证请求: string
    交接班次: string
    送检凭据: string
  }[]
}

export type GeneticTodo = {
  id: number
  样本编号: string
  来源个体: string
  status: string
  missing: string[]
  补证请求: string
  交接班次: string
  名额占用: string
  送检安排: string
  救护记录ID: number | null
}

export type GeneticTodosResult = {
  todos: GeneticTodo[]
  total: number
  quota: LabQuota
}

export type HandoverResult = {
  rescue: Record<string, unknown> & { id: number; 救护对象: string; 救护人: string }
  shift: string
  missing: string[]
  samples: {
    id: number
    样本编号: string
    status: string
    missing: string[]
    采集凭据: string
    交接班次: string
    名额占用: string
    送检安排: string
    送检凭据: string
  }[]
  quota: LabQuota
}

export async function loadGeneticTodos(): Promise<GeneticTodosResult> {
  const response = await request('/api/cross/genetic-sample-todos')
  if (!response.ok) throw new Error('送检待办读取失败')
  return await response.json()
}

export async function loadHandover(rescueId: number): Promise<HandoverResult> {
  const response = await request(`/api/cross/rescue-handover/${rescueId}`)
  if (!response.ok) throw new Error('救护交接详情读取失败')
  return await response.json()
}

export async function loadLabQuota(): Promise<LabQuota> {
  const response = await request('/api/cross/lab-quota')
  if (!response.ok) throw new Error('实验室送检名额读取失败')
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}
