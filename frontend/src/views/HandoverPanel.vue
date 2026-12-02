<template>
  <section class="handover" data-testid="handover-impact">
    <header class="handover-head">
      <div>
        <h3>下一期监测移交</h3>
        <p class="handover-sub">
          按物种档案核对当前部署，再按设备影响清单把设备交给下一期监测组。
        </p>
      </div>
      <button class="btn" type="button" data-testid="handover-refresh" @click="reload">刷新清单</button>
    </header>

    <p v-if="loading" class="handover-note">正在核对部署与移交清单…</p>
    <p v-else-if="errorMessage" class="error-text">{{ errorMessage }}</p>

    <template v-else-if="impact">
      <article class="deploy-check">
        <h4>按物种档案核对当前部署</h4>
        <p data-testid="deploy-summary">{{ impact.deployment_check.summary }}</p>
        <div class="deploy-grid">
          <div>
            <span class="deploy-label">已部署活跃设备</span>
            <ul>
              <li v-for="device in impact.deployment_check.deployed_devices" :key="device.record_id">
                {{ device['设备编号'] }} · {{ device['佩戴对象'] }} · {{ device['状态'] }}
              </li>
              <li v-if="!impact.deployment_check.deployed_devices.length" class="muted">无</li>
            </ul>
          </div>
          <div>
            <span class="deploy-label">下一期待移交设备</span>
            <ul>
              <li v-for="device in impact.deployment_check.pending_handover" :key="device.record_id">
                {{ device['设备编号'] }} · {{ device['监测组'] }} · {{ device['状态'] }}
              </li>
              <li v-if="!impact.deployment_check.pending_handover.length" class="muted">无</li>
            </ul>
          </div>
        </div>
        <p v-if="impact.excluded_same_code.length" class="excluded" data-testid="handover-excluded">
          已排除同名设备：
          <span v-for="item in impact.excluded_same_code" :key="item.record_id">
            {{ item['设备编号'] }}（{{ item['物种名称'] }}#{{ item.record_id }}）{{ item.reason }}
          </span>
        </p>
      </article>

      <p class="handover-note">{{ message }}</p>

      <div class="group-grid">
        <article
          v-for="group in impact.groups"
          :key="group.group"
          class="group-card"
          :data-testid="`handover-group-${group.group}`"
        >
          <h4>{{ group.group }} · 当前确能领取</h4>
          <p class="group-claimable">
            <span v-if="group.claimable_devices.length">
              {{ group.claimable_devices.map((d) => d['设备编号']).join('、') }}
            </span>
            <span v-else class="muted">暂无（先核验原监测安排设备）</span>
          </p>

          <table class="handover-table">
            <thead>
              <tr><th>设备</th><th>原安排</th><th>交接状态</th><th>能否领取</th><th>办理</th></tr>
            </thead>
            <tbody>
              <tr
                v-for="device in group.planned_devices"
                :key="device.record_id"
                :data-testid="`handover-device-${group.group}-${device.record_id}`"
              >
                <td>{{ device['设备编号'] }}<small>#{{ device.record_id }}</small></td>
                <td>{{ device['原安排监测组'] || '—' }}</td>
                <td>{{ device['交接状态'] }}<small v-if="device.held_by"> · 持有 {{ device.held_by }}</small></td>
                <td>
                  <span v-if="device.claimable" class="ok">可领</span>
                  <span v-else-if="device.verify_required" class="warn">待核验</span>
                  <span v-else class="muted">不可领</span>
                  <small>{{ device.reason }}</small>
                </td>
                <td class="handover-actions">
                  <button
                    v-if="device.verify_required"
                    class="link"
                    type="button"
                    :data-testid="`handover-verify-${group.group}-${device.record_id}`"
                    @click="verify(device)"
                  >现场核验</button>
                  <button
                    v-if="device.claimable"
                    class="link"
                    type="button"
                    :data-testid="`handover-claim-${group.group}-${device.record_id}`"
                    @click="claim(device)"
                  >接领</button>
                  <button
                    v-if="device['交接状态'] === '已核准' && device.held_by === group.group"
                    class="link"
                    type="button"
                    :data-testid="`handover-signoff-${group.group}-${device.record_id}`"
                    @click="signoff(device)"
                  >手持端签出</button>
                  <button
                    v-if="device['交接状态'] === '已签出' && device.held_by === group.group"
                    class="link"
                    type="button"
                    :data-testid="`handover-submit-${group.group}-${device.record_id}`"
                    @click="submitReceipt(device)"
                  >补交原现场签收</button>
                  <button
                    v-if="device.deployable"
                    class="link"
                    type="button"
                    :data-testid="`handover-deploy-${group.group}-${device.record_id}`"
                    @click="deploy(device)"
                  >确认部署</button>
                </td>
              </tr>
              <tr v-if="!group.planned_devices.length">
                <td colspan="5" class="muted">本组暂无移交安排</td>
              </tr>
            </tbody>
          </table>

          <div v-if="group.receipts.length" class="receipts">
            <span class="deploy-label">本组申请与办理结果</span>
            <ul>
              <li
                v-for="receipt in group.receipts"
                :key="receipt.id"
                :data-testid="`handover-receipt-${group.group}-${receipt.id}`"
              >
                {{ receipt['移交单号'] }} · {{ receipt['设备编号'] }} · {{ receipt['验收单号'] }} ·
                {{ receipt.交接状态 }} · {{ receipt['结果说明'] }}
              </li>
            </ul>
          </div>
        </article>
      </div>

      <article v-if="impact.handover_summary.length" class="handover-summary" data-testid="handover-summary">
        <h4>交接回执：谁获得了设备</h4>
        <table class="handover-table">
          <thead>
            <tr><th>设备</th><th>实际接走</th><th>状态</th><th>另一组下一步可换</th></tr>
          </thead>
          <tbody>
            <tr v-for="row in impact.handover_summary" :key="row.record_id">
              <td>{{ row['设备编号'] }}</td>
              <td>{{ row.holder }}</td>
              <td>{{ row.status }}</td>
              <td>
                <template v-if="row.other_group_next_device">
                  {{ row.other_group }}：{{ row.other_group_next_device }}（先{{ row.other_group_next_action }}）
                </template>
                <span v-else class="muted">—</span>
              </td>
            </tr>
          </tbody>
        </table>
      </article>
    </template>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'

import { loadHandoverImpact, runHandoverAction } from '@/api/backend-service'
import type { HandoverDevice, HandoverImpact } from '@/api/backend-service'

const props = defineProps<{ speciesId: number }>()

const impact = ref<HandoverImpact | null>(null)
const loading = ref(false)
const errorMessage = ref('')
const message = ref('')

async function reload() {
  loading.value = true
  errorMessage.value = ''
  try {
    impact.value = await loadHandoverImpact(props.speciesId)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '监测移交视图读取失败'
  } finally {
    loading.value = false
  }
}

function formFor(device: HandoverDevice): string {
  return String(device.receipt?.['验收单号'] ?? '')
}

async function run(action: string, device: HandoverDevice, group: string) {
  errorMessage.value = ''
  message.value = ''
  try {
    const result = await runHandoverAction(props.speciesId, action, {
      group,
      device_id: device.record_id,
      device_code: device['设备编号'],
      form_no: formFor(device) || undefined,
      receipt_no: device.receipt_no || undefined,
    })
    message.value = result.message
    if (!result.ok) errorMessage.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '办理失败'
  }
}

function verify(device: HandoverDevice) {
  return run('核验', device, device['监测组'])
}

function claim(device: HandoverDevice) {
  return run('接领', device, device['监测组'])
}

function signoff(device: HandoverDevice) {
  return run('签出', device, device['监测组'])
}

function submitReceipt(device: HandoverDevice) {
  return run('补交签收', device, device['监测组'])
}

function deploy(device: HandoverDevice) {
  return run('确认部署', device, device['监测组'])
}

onMounted(reload)
watch(() => props.speciesId, reload)
</script>

<style scoped>
.handover {
  margin: 16px 0;
  padding: 16px;
  background: #f8fbf7;
  border: 1px solid var(--border);
  border-radius: 10px;
}
.handover-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
}
.handover-head h3 { margin: 0; }
.handover-sub { color: var(--muted); font-size: 13px; margin: 4px 0 12px; }
.handover-note { color: var(--muted); font-size: 13px; min-height: 1em; }
.deploy-check,
.group-card,
.handover-summary {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 12px;
  margin-bottom: 12px;
}
.deploy-check h4,
.group-card h4,
.handover-summary h4 { margin: 0 0 8px; }
.deploy-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.deploy-label { font-size: 12px; color: var(--muted); display: block; margin-bottom: 4px; }
.deploy-grid ul,
.receipts ul { margin: 0; padding-left: 18px; font-size: 13px; }
.excluded { font-size: 12px; color: #92400e; margin: 8px 0 0; }
.group-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 12px; }
.group-claimable { font-size: 13px; margin: 0 0 8px; color: #166534; font-weight: 600; }
.handover-table { width: 100%; border-collapse: collapse; font-size: 12px; }
.handover-table th,
.handover-table td {
  border-bottom: 1px solid #eef2ee;
  text-align: left;
  padding: 6px 6px;
  vertical-align: top;
}
.handover-table small { display: block; color: var(--muted); font-size: 11px; }
.handover-actions .link { min-height: 0; margin-right: 8px; font-size: 12px; }
.receipts { margin-top: 10px; }
.ok { color: #166534; font-weight: 600; }
.warn { color: #92400e; font-weight: 600; }
.muted { color: var(--muted); }
@media (max-width: 720px) {
  .deploy-grid { grid-template-columns: 1fr; }
}
</style>
