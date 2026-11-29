export interface ErrorCodeCopy {
  title: string;
  message: string;
  hint: string;
}

export const ERROR_CODE_COPY = {
  UNAUTHORIZED: {
    title: '需要重新登录',
    message: '登录状态已失效，暂时无法读取请求的内容。',
    hint: '重新登录后刷新此页；如果仍然无法访问，请联系课题所有者。',
  },
  FORBIDDEN: {
    title: '没有访问权限',
    message: '当前账号无权查看这份内容。',
    hint: '切换有权限的账号；如果是别人分享的盒子，请让所有者添加权限。',
  },
  NOT_FOUND: {
    title: '内容不存在',
    message: '请求的盒子或资料可能已被删除，或地址里的 ID 有误。',
    hint: '返回列表刷新后再试；如果是旧链接，请联系分享人确认。',
  },
  PARSE_FAILED: {
    title: '文件解析失败',
    message: '未能从文件中提取可用的正文或表格内容。',
    hint: '换一份带文本层的文件，或改用「粘贴正文」重新导入。',
  },
  PAPER_PARSE_FAILED: {
    title: '论文解析失败',
    message: '这篇论文没有成功提取出正文，暂时不能阅读或引用。',
    hint: '重新解析，或改用「粘贴正文」导入；扫描件请先做 OCR。',
  },
  PAPER_PARTIAL_TEXT: {
    title: '正文不完整',
    message: '只提取到论文的部分正文，后续结论可能缺少上下文。',
    hint: '可以继续阅读已解析部分；需要完整引用时重新解析或补充正文。',
  },
  FILE_TOO_LARGE: {
    title: '文件超过大小上限',
    message: '这个文件超出了当前允许的上传大小。',
    hint: '压缩文件或拆分后再上传；论文也可以改用「粘贴正文」。',
  },
  UNSUPPORTED_TYPE: {
    title: '不支持的文件类型',
    message: '当前只支持 PDF/CAJ 论文与 CSV 数据集。',
    hint: '转换成支持的类型后再试，或确认文件不是空文件。',
  },
  PARSE_CAJ_UNSUPPORTED_FORMAT: {
    title: 'CAJ 没有可提取的文本层',
    message: '这份 HN/C8 CAJ 没有可检索的文本，服务器无法恢复正文。',
    hint: '请在知网客户端或 CAJViewer 中导出 PDF，再上传 PDF。',
  },
  PARSE_CAJ_CONVERSION_FAILED: {
    title: 'CAJ 转换失败',
    message: 'CAJ 文件没有成功转换为可读取的 PDF。',
    hint: '请在知网客户端导出 PDF 后再上传；也可以用「粘贴正文」导入。',
  },
  LLM_API_KEY_REQUIRED: {
    title: '需要 LLM API Key',
    message: 'Agent 尚未配置模型 API Key，暂时不能生成回答。',
    hint: '在 Agent 面板提交你的 DeepSeek API Key；Key 只保存在当前浏览器会话，不写入服务器。',
  },
  LLM_TIMEOUT: {
    title: '分析等待超时',
    message: '这次请求在模型侧没有及时完成。',
    hint: '重试一次；如果问题较大，可以先缩小问题范围。',
  },
  INSUFFICIENT_EVIDENCE: {
    title: '盒内证据不足',
    message: '现有资料不足以支撑这个结论。',
    hint: '换一个更贴近盒内资料的问题，或先补充相关论文。',
  },
  INCOMPATIBLE_DATA: {
    title: '数据条件不一致',
    message: '实验条件或单位不可直接合并，系统不会强行给出合并结果。',
    hint: '改为分开分析，或补充同条件的实验数据后再比较。',
  },
  MAPPING_NOT_CONFIRMED: {
    title: '变量映射未确认',
    message: '还有必需变量没有确认映射，暂时不能进入可比性检查或拟合。',
    hint: '回到变量映射，确认所有必需列后再继续。',
  },
  RATE_LIMITED: {
    title: '请求太频繁',
    message: '短时间内请求次数超出限制。',
    hint: '稍等几秒后重试，不必反复点击。',
  },
  INTERNAL: {
    title: '服务暂时不可用',
    message: '服务端没有完成这次请求，可能是网络或服务异常。',
    hint: '先重试；如果持续失败，请把页面上的请求 ID 发给成员 B。',
  },
  CSV_ENCODING_UNSUPPORTED: {
    title: '无法识别文件编码',
    message: '无法识别文件编码，请另存为 UTF-8 CSV 后重试',
    hint: '用 Excel 或编辑器另存为 UTF-8 CSV，再重新上传。',
  },
  CSV_LIMIT_EXCEEDED: {
    title: 'CSV 超出首版限制',
    message: '首版只接受不超过 10 MB、100,000 行、100 列的单表 CSV。',
    hint: '拆分或裁剪数据后重新上传；系统不会静默截断。',
  },
  INVALID_CSV: {
    title: 'CSV 结构无法读取',
    message: '没有找到有效表头或分隔符，解析被拒绝。',
    hint: '确认文件是逗号分隔、只有一行表头后重试。',
  },
  CSV_TOO_LARGE: {
    title: 'CSV 文件超过大小上限',
    message: '文件超过 10MB 限制',
    hint: '压缩或拆分 CSV 后再上传。',
  },
  CSV_TOO_MANY_ROWS: {
    title: 'CSV 行数超出限制',
    message: '数据行数超过 100,000 行',
    hint: '筛选或拆分数据后重新上传。',
  },
  CSV_TOO_MANY_COLUMNS: {
    title: 'CSV 列数超出限制',
    message: '列数超过 100 列',
    hint: '删除无关列或拆分文件后重新上传。',
  },
  CSV_NO_HEADER: {
    title: 'CSV 缺少表头',
    message: '未检测到表头行',
    hint: '确认第一行是逗号分隔的列名，然后重试。',
  },
  CSV_MIXED_TYPES: {
    title: 'CSV 列类型不一致',
    message: '某些列包含混合类型，请检查原始数据',
    hint: '统一该列的数据类型后再上传，例如全部填数字或全部填文本。',
  },
  ANALYSIS_FAILED: {
    title: '分析未能完成',
    message: '这次分析没有生成可用结果，上游数据或服务可能暂时不可用。',
    hint: '重试分析；如果持续失败，回到数据集检查映射与可比性结论。',
  },
  COMPARABILITY_UNKNOWN: {
    title: '可比性尚未确认',
    message: '仍有维度无法判断是否可比，系统不会自动合并。',
    hint: '逐项确认未知维度，或选择分开分析。',
  },
  CHART_DATA_EXPIRED: {
    title: '图表数据已过期',
    message: '图表依赖的数据点已被清理或不再可用。',
    hint: '回到数据集重新生成分析。',
  },
  FIT_INSUFFICIENT_SAMPLES: {
    title: '样本不足以拟合',
    message: '可用于拟合的数据点少于最低要求。',
    hint: '补充数据或改用分开分析。',
  },
} as const satisfies Record<string, ErrorCodeCopy>;

export type ErrorCode = keyof typeof ERROR_CODE_COPY;

const FALLBACK_MESSAGE = '请求失败，请稍后重试。';
const FALLBACK_HINT = '请重试；如果持续失败，请把错误码和请求 ID 发给成员 B。';

export function isKnownErrorCode(
  code: string | null | undefined,
): code is ErrorCode {
  return (
    typeof code === 'string' &&
    Object.prototype.hasOwnProperty.call(ERROR_CODE_COPY, code)
  );
}

export function getErrorCopy(
  code: string | null | undefined,
): ErrorCodeCopy | null {
  return isKnownErrorCode(code) ? ERROR_CODE_COPY[code] : null;
}

export function getErrorTitle(
  code: string | null | undefined,
  fallback = '请求失败',
): string {
  return getErrorCopy(code)?.title ?? fallback;
}

/** 已知 code 用集中文案；未知 code 回退调用方给出的 error.message。 */
export function getErrorMessage(
  code: string | null | undefined,
  fallbackMessage = FALLBACK_MESSAGE,
): string {
  return getErrorCopy(code)?.message ?? fallbackMessage;
}

export function getErrorHint(
  code: string | null | undefined,
  fallbackHint = FALLBACK_HINT,
): string {
  return getErrorCopy(code)?.hint ?? fallbackHint;
}