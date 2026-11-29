export const EVIDENCE_COPY = {
  preview: {
    notFound: '来源已移除',
    noTranslation: '暂无译文',
    loading: '正在加载引用…',
  },
  jump: {
    paperMissing: '来源论文已不在当前盒子',
    spanMissing: '来源片段已移除',
    crossPageHint: '跨页引用，请按原文核对',
    cannotLocate: '无法精确定位，请按原文核对',
  },
  badge: {
    ariaLabel: (index: number) => `引用第 ${index} 条，点击跳转原文`,
    customAriaLabel: (label: string) => `引用「${label}」，点击跳转原文`,
  },
  link: {
    ariaLabel: (page: number) => `跳转到论文第 ${page} 页`,
  },
} as const;
