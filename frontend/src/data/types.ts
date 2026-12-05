/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  delegation?: { actions: string[]; tractField: string }
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

/** 代理办理时随动作提交的委托依据。 */
export type DelegateContext = {
  agentName: string
  agentId: string
  delegationCode: string
  tract: string
  deliveryNo: string
}

export type OperatorInfo = {
  委托编号: string
  代理人: string
  代理人工号: string
  委托岗位: string
  委托人: string
  小班范围: string[]
}

export type DelegationInfo = {
  委托编号: string
  委托人: string
  委托岗位: string
  代理人: string
  代理人工号: string
  小班范围: string[]
  代签环节: string[]
  状态: string
  生效日期: string
  失效日期: string
}

export type DeliveryInfo = {
  送件号: string
  环节: string[]
  小班: string
  送件人: string
  代理人工号: string
  委托编号: string
  回执状态: string
  凭据状态: string
  凭据摘要: string
  可补交人: string | null
  是否可补交: boolean
  结论编号: string | null
  送件是否能再用于批准: boolean
}

export type ConclusionInfo = {
  委托编号: string
  实际代理人: string
  原落款人: string
  原落款岗位: string
  原落款日期?: string
  批准日期?: string
  确认日期?: string
  送件号?: string | null
  结论编号?: string
  小班: string
  环节: string
  状态: string
}

/** 复评页与恢复页共用的代理审批视图。 */
export type ApprovalView = {
  小班范围: string[]
  小班: string
  环节: string
  当前可办理: OperatorInfo[]
  已生效结论: ConclusionInfo[]
  送件记录: DeliveryInfo[]
  旧委托?: DelegationInfo[]
  恢复审批进展?: ConclusionInfo[]
  提示?: string
  状态?: string
  方案?: number
  评估?: number
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
