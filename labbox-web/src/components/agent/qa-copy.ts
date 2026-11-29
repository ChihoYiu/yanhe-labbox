export const QA_COPY = {
  /** partial 且后端没有 warnings 时的唯一兜底文案（路径 B）。 */
  partialFallback: '部分结论：系统未能覆盖全部资料，请核对引用或补充文献。',
  /** 回答提到论文事实但没有 Citation。 */
  noCitations: '未找到可核对引用：回答中的论文事实暂时无法回到原文核验。',
  /** 引用无法精确定位到段落/页。 */
  evidenceNotFound: '无法精确定位到原文位置，已展示引用原文供核对。',
  emptyTitle: '还没有问答记录',
  emptyDescription: '基于盒内论文与证据提问；回答会给出可回到原文的引用。',
  placeholder: '向 Agent 提问，例如：三篇论文的 T80 分别多少？',
  submit: '发送',
  retry: '重试',
  abort: '停止生成',
  loading: '正在生成回答…',
  failedTitle: '回答生成失败',
  noAnswer: '这条记录没有回答正文。',
} as const;
