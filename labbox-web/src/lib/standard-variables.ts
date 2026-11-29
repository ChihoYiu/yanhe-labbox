/** 标准变量候选表（P12 临时前端常量；待 B 提供接口后替换为 TanStack Query）。 */
export interface StandardVariable {
  name: string;
  label: string;
  unit: string | null;
}

// TODO(P12): B 提供标准变量接口后迁移，组件不得再维护第二份。
export const STANDARD_VARIABLES: StandardVariable[] = [
  { name: '组别', label: '组别', unit: null },
  { name: 'T80', label: 'T80 寿命', unit: 'h' },
  { name: 'PCE', label: '光电转换效率', unit: '%' },
  { name: '相对湿度', label: '相对湿度', unit: '%' },
  { name: '温度', label: '温度', unit: '°C' },
  { name: 'pH', label: 'pH', unit: null },
  { name: '吸附剂投加量', label: '吸附剂投加量', unit: 'mg' },
  { name: '初始浓度', label: '初始浓度', unit: 'mg/L' },
  { name: '平衡吸附量', label: '平衡吸附量', unit: 'mg/g' },
  { name: '去除率', label: '去除率', unit: '%' },
  { name: '接触时间', label: '接触时间', unit: 'min' },
  { name: '转速', label: '转速', unit: 'rpm' },
  { name: '时间', label: '时间', unit: 'h' },
];

export function standardVariable(name: string): StandardVariable | undefined {
  return STANDARD_VARIABLES.find((item) => item.name === name);
}
