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
  group?: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify(group ? { action, group } : { action }),
  })
  return await response.json()
}

export type HandoverDevice = {
  record_id: number
  '设备编号': string
  '设备类型': string
  '佩戴对象': string
  '设备状态': string
  '交接状态': string
  监测组: string
  原安排监测组: string
  claimable: boolean
  verify_required: boolean
  held_by: string
  receipt_no: string
  deployable: boolean
  deployment_token: string
  reason: string
  receipt: HandoverReceipt | null
  attempts: HandoverReceipt[]
}

export type HandoverReceipt = {
  id: number
  status: string
  '移交单号': string
  '物种名称': string
  监测组: string
  '设备编号': string
  '设备记录ID': number
  '验收单号': string
  '接收人': string
  '验收人': string
  '验收时间': string
  '办理渠道': string
  交接状态: string
  '结果说明': string
  [field: string]: string | number | boolean | null
}

export type HandoverGroup = {
  group: string
  planned_devices: HandoverDevice[]
  claimable_devices: HandoverDevice[]
  held_devices: HandoverDevice[]
  deployable_devices: HandoverDevice[]
  receipts: HandoverReceipt[]
}

export type HandoverImpact = {
  species: EntryRow
  deployment_check: {
    species_name: string
    registered: boolean
    deployed_devices: { record_id: number; '设备编号': string; '佩戴对象': string; '状态': string }[]
    pending_handover: { record_id: number; '设备编号': string; 监测组: string; 状态: string }[]
    summary: string
  }
  groups: HandoverGroup[]
  receipts: HandoverReceipt[]
  handover_summary: {
    '设备编号': string
    record_id: number
    holder: string
    status: string
    receipt_no: string
    signed: boolean
    other_group: string
    other_group_next_device: string
    other_group_next_record_id: number | null
    other_group_next_action: string
  }[]
  excluded_same_code: { record_id: number; '设备编号': string; '物种名称': string; '佩戴对象': string; reason: string }[]
}

export async function loadHandoverImpact(speciesId: number): Promise<HandoverImpact> {
  const response = await request(`/api/species_register/${speciesId}/handover-impact`)
  if (!response.ok) throw new Error('监测移交视图读取失败')
  return await response.json()
}

export async function runHandoverAction(
  speciesId: number,
  action: string,
  payload: {
    group: string
    device_id?: number
    device_code?: string
    form_no?: string
    receipt_no?: string
    actor?: string
  },
): Promise<{ ok: boolean; message: string; receipt: HandoverReceipt | null }> {
  const response = await request(`/api/species_register/${speciesId}/handover-actions`, {
    method: 'POST',
    body: JSON.stringify({ action, ...payload }),
  })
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
