import type {
  AnalysisMetric,
  AnalysisResult,
  Box,
  CompatibilityItem,
  CompatibilityResult,
  Dataset,
  DatasetColumn,
  EvidenceSpan,
  ExperimentInfo,
  Paper,
  QARecord,
  TranslationSegment,
  VariableMapping,
} from '@/contracts/domain';

export const DEMO_BOX_ID = 'box-perovskite';
export const SCHEMA_VERSION = '1.0';

const T0 = '2026-11-02T09:12:00.000Z';
const T1 = '2026-11-18T14:30:00.000Z';

export const seedBoxes: Box[] = [
  {
    id: DEMO_BOX_ID,
    schema_version: SCHEMA_VERSION,
    name: '钙钛矿太阳能电池稳定性',
    description:
      '比较文献与本实验室加速老化数据，判断 T80 寿命是否可比，再决定能否合并拟合。',
    created_at: T0,
    updated_at: T1,
    paper_ids: ['paper-additive', 'paper-moisture', 'paper-partial', 'paper-hts'],
    dataset_ids: ['ds-comparable', 'ds-mismatch'],
    analysis_ids: [
      'ar-fit',
      'ar-separate',
      'ar-comparability-comparable',
      'ar-comparability-confirm',
      'ar-comparability-incompatible',
    ],
  },
];

const additivePage1Paragraphs = [
  'We investigate the moisture stability of FA0.85Cs0.15Pb(I0.9Br0.1)3 films passivated with phenethylammonium iodide (PEAI). Devices retained 80% of their initial efficiency after 1,200 h at 85 °C and 85% relative humidity under ISOS-D-3 conditions.',
  'The PEAI additive suppressed the formation of PbI2 and reduced trap density by a factor of three. The T80 lifetime increased from 420 h (control) to 1,200 h (PEAI).',
];

const additivePage2Paragraphs = [
  'The initial power conversion efficiency was 22.4% on the reverse scan. Encapsulation was not varied across samples, and the film thickness was not reported.',
];

const moisturePage1Paragraphs = [
  'We aged MAPbI3 films at 25 °C and 60% RH in the dark. The T80 lifetime was 450 h, measured by tracking the normalized PCE every 24 h.',
  'Degradation followed first-order kinetics with a rate constant of 2.2 × 10^-3 h^-1. Samples with a 300 nm film thickness showed no visible bleaching within the first 100 h.',
];

const moisturePage2Paragraphs = [
  'Initial PCE averaged 19.1% over 12 devices. The humidity chamber was calibrated weekly; temperature was held within ±1 °C.',
];

function paper(
  fields: Pick<Paper, 'id' | 'title' | 'authors' | 'year' | 'abstract' | 'source_url' | 'doi' | 'file_name'> &
    Partial<Paper>,
): Paper {
  return {
    schema_version: SCHEMA_VERSION,
    box_id: DEMO_BOX_ID,
    language: 'en',
    source_type: 'pdf_upload',
    file_size_bytes: null,
    file_ref: null,
    processing_status: 'completed',
    warnings: [],
    error: null,
    pages: [],
    created_at: T0,
    updated_at: T1,
    ...fields,
  };
}

export const seedPapers: Paper[] = [
  paper({
    id: 'paper-additive',
    title: '添加剂工程提升 FA/Cs 钙钛矿电池的湿热稳定性',
    authors: ['Lin, Y.', 'Zhao, M.', 'Chen, R.'],
    year: 2023,
    abstract:
      '在 FA0.85Cs0.15Pb(I0.9Br0.1)3 薄膜中引入 PEAI 添加剂，并在 ISOS-D-3 条件下评估器件寿命，T80 由 420 h 提升至 1,200 h。',
    source_url: 'https://doi.org/10.1000/pv.2023.0142',
    doi: '10.1000/pv.2023.0142',
    file_name: 'additive_engineering_2023.pdf',
    pages: [
      { page_number: 1, paragraphs: additivePage1Paragraphs },
      { page_number: 2, paragraphs: additivePage2Paragraphs },
    ],
  }),
  paper({
    id: 'paper-moisture',
    title: 'Controlled-humidity aging of MAPbI3 films: the 60% RH case',
    authors: ['Park, J.', 'Silva, A.'],
    year: 2022,
    abstract:
      '在 25 °C、60% RH 暗态下老化 MAPbI3 薄膜，T80 约 450 h，初始 PCE 平均 19.1%。',
    source_url: 'https://doi.org/10.1000/pv.2022.0088',
    doi: '10.1000/pv.2022.0088',
    file_name: 'controlled_humidity_aging_2022.pdf',
    pages: [
      { page_number: 1, paragraphs: moisturePage1Paragraphs },
      { page_number: 2, paragraphs: moisturePage2Paragraphs },
    ],
  }),
  paper({
    id: 'paper-partial',
    title: '界面钝化与湿度循环稳定性（部分解析）',
    authors: ['Nakamura, H.', 'Wei, Q.'],
    year: 2024,
    abstract:
      '在湿度循环条件下比较两种界面钝化策略，报告 T80 与迟滞变化；原始 PDF 第 2 页表格未能解析。',
    source_url: 'https://doi.org/10.1000/pv.2024.0066',
    doi: '10.1000/pv.2024.0066',
    file_name: 'interface_passivation_partial_2024.pdf',
    processing_status: 'partial',
    warnings: [
      '第 2 页表格未解析，缺少部分样本量信息。',
      '第 3 页图注未提取，引用图数据前请核对原文。',
    ],
    pages: [
      {
        page_number: 1,
        paragraphs: [
          '界面钝化层在湿度循环中抑制了离子迁移，对照组与钝化组的 T80 分别为 310 h 与 520 h。',
          '所有器件在 25 °C、60% RH 下进行 1,000 h 循环老化，每小时记录一次 PCE。',
        ],
      },
      {
        page_number: 2,
        paragraphs: [
          '钝化组在 500 h 后仍保持初始效率的 82%，对照组降至 61%。',
          '样本量与统计区间见原文表格，本系统未成功提取该表格。',
        ],
      },
    ],
  }),
  paper({
    id: 'paper-hts',
    title: 'High-throughput aging of perovskite mini-modules（扫描件）',
    authors: ['Wang, L.', 'Fischer, D.'],
    year: 2024,
    abstract:
      '对钙钛矿迷你组件做高通量老化筛选。原始文件为扫描 PDF，当前无法提取正文。',
    source_url: 'https://doi.org/10.1000/pv.2024.0210',
    doi: '10.1000/pv.2024.0210',
    file_name: 'high_throughput_aging_2024.pdf',
    processing_status: 'failed',
    error: {
      code: 'PARSE_FAILED',
      message: 'PDF 为扫描件，未检测到可提取文本层。请改用“粘贴正文”重新导入。',
    },
    warnings: ['PDF 为扫描件，未检测到可提取文本层。'],
    pages: [],
  }),
];

export const seedTranslations: TranslationSegment[] = [
  {
    id: 'tr-1',
    paper_id: 'paper-additive',
    page_number: 1,
    paragraph_index: 0,
    original_text: additivePage1Paragraphs[0],
    translated_text:
      '我们研究了用苯乙基碘化铵（PEAI）钝化的 FA0.85Cs0.15Pb(I0.9Br0.1)3 薄膜的湿气稳定性。在 ISOS-D-3 条件下（85 °C、85% 相对湿度），器件老化 1,200 小时后仍保持初始效率的 80%。',
    status: 'translated',
  },
  {
    id: 'tr-2',
    paper_id: 'paper-additive',
    page_number: 1,
    paragraph_index: 1,
    original_text: additivePage1Paragraphs[1],
    translated_text:
      'PEAI 添加剂抑制了 PbI2 的生成，并将缺陷密度降低到原来的三分之一。T80 寿命由对照组的 420 小时提升至 1,200 小时。',
    status: 'translated',
  },
  {
    id: 'tr-3',
    paper_id: 'paper-additive',
    page_number: 2,
    paragraph_index: 0,
    original_text: additivePage2Paragraphs[0],
    translated_text:
      '反扫测得初始光电转换效率为 22.4%。各样品封装方式一致，但论文未报告薄膜厚度。',
    status: 'translated',
  },
  {
    id: 'tr-4',
    paper_id: 'paper-moisture',
    page_number: 1,
    paragraph_index: 0,
    original_text: moisturePage1Paragraphs[0],
    translated_text:
      '我们在暗态、25 °C、60% 相对湿度下老化 MAPbI3 薄膜。每 24 小时跟踪一次归一化 PCE，T80 寿命为 450 小时。',
    status: 'translated',
  },
  {
    id: 'tr-5',
    paper_id: 'paper-moisture',
    page_number: 1,
    paragraph_index: 1,
    original_text: moisturePage1Paragraphs[1],
    translated_text:
      '降解遵循一级动力学，速率常数为 2.2 × 10^-3 h^-1。厚度 300 nm 的样品在前 100 小时内未见明显漂白。',
    status: 'translated',
  },
  {
    id: 'tr-6',
    paper_id: 'paper-moisture',
    page_number: 2,
    paragraph_index: 0,
    original_text: moisturePage2Paragraphs[0],
    translated_text:
      '12 个器件的初始 PCE 平均为 19.1%。湿度箱每周校准，温度保持在 ±1 °C 以内。',
    status: 'translated',
  },
];

function evidenceSpan(
  id: string,
  paper_id: string,
  paragraph_index: number,
  text: string,
  translated_text: string | null,
): EvidenceSpan {
  return {
    id,
    schema_version: SCHEMA_VERSION,
    box_id: DEMO_BOX_ID,
    paper_id,
    section: 'Results',
    page_start: 1,
    page_end: 1,
    paragraph_index,
    text,
    translated_text,
    language: 'en',
    created_at: T0,
  };
}

export const seedEvidence: EvidenceSpan[] = [
  evidenceSpan('ev-1', 'paper-additive', 0, additivePage1Paragraphs[0], seedTranslations[0].translated_text),
  evidenceSpan('ev-2', 'paper-moisture', 0, moisturePage1Paragraphs[0], seedTranslations[3].translated_text),
  evidenceSpan('ev-3', 'paper-additive', 1, additivePage1Paragraphs[1], seedTranslations[1].translated_text),
  evidenceSpan('ev-4', 'paper-moisture', 1, moisturePage1Paragraphs[1], seedTranslations[4].translated_text),
  // P10 调试夹具：没有页码/段落序号，用于手动验证「无法精确定位」。
  {
    ...evidenceSpan('ev-debug-unlocated', 'paper-additive', 0, 'P10 调试：该片段没有页码与段落序号，无法精确定位。', null),
    section: null,
    page_start: null,
    page_end: null,
    paragraph_index: null,
  },
  // P10 调试夹具：所属论文不存在，用于手动验证「来源论文已不在当前盒子」。
  evidenceSpan('ev-debug-orphan', 'paper-deleted', 0, 'P10 调试：所属论文已被移除。', null),
];

export const seedExperimentInfos: ExperimentInfo[] = [
  {
    id: 'exp-additive',
    schema_version: SCHEMA_VERSION,
    box_id: DEMO_BOX_ID,
    paper_id: 'paper-additive',
    name: 'PEAI additive group',
    research_object: 'FA/Cs 混合阳离子钙钛矿薄膜太阳能电池',
    materials: [
      {
        name: 'material',
        raw_value: 'FA0.85Cs0.15Pb(I0.9Br0.1)3 + PEAI',
        normalized_value: null,
        normalized_unit: null,
        unit: null,
        evidence_ids: ['ev-1'],
        review_status: 'needs_review',
      },
    ],
    methods: [
      {
        name: 'aging_protocol',
        raw_value: 'ISOS-D-3（85 °C / 85% RH）',
        normalized_value: null,
        normalized_unit: null,
        unit: null,
        evidence_ids: ['ev-1'],
        review_status: 'pending',
      },
    ],
    variables: [
      {
        name: 'humidity',
        raw_value: '85% RH',
        normalized_value: 85,
        normalized_unit: '%',
        unit: '%',
        evidence_ids: ['ev-1'],
        review_status: 'pending',
        role: 'control',
        data_type: 'number',
      },
      {
        name: 't80_lifetime',
        raw_value: '1,200 h',
        normalized_value: 1200,
        normalized_unit: 'h',
        unit: 'h',
        evidence_ids: ['ev-1', 'ev-3'],
        review_status: 'pending',
        role: 'dependent',
        data_type: 'number',
      },
    ],
    conditions: [
      {
        name: 'temperature',
        raw_value: '85 °C',
        normalized_value: 85,
        normalized_unit: '°C',
        unit: '°C',
        evidence_ids: ['ev-1'],
        review_status: 'pending',
      },
    ],
    results: [
      {
        name: 't80',
        raw_value: '1,200 h（PEAI）',
        normalized_value: 1200,
        normalized_unit: 'h',
        unit: 'h',
        evidence_ids: ['ev-1', 'ev-3'],
        review_status: 'pending',
      },
    ],
    limitations: ['未报告批次间差异', '封装方式未区分'],
    evidence_ids: ['ev-1', 'ev-3'],
    review_status: 'needs_review',
    created_at: T0,
    updated_at: T1,
  },
  {
    id: 'exp-moisture',
    schema_version: SCHEMA_VERSION,
    box_id: DEMO_BOX_ID,
    paper_id: 'paper-moisture',
    name: 'Controlled humidity group',
    research_object: 'MAPbI3 薄膜',
    materials: [
      {
        name: 'material',
        raw_value: 'MAPbI3, ~300 nm',
        normalized_value: null,
        normalized_unit: null,
        unit: null,
        evidence_ids: ['ev-4'],
        review_status: 'needs_review',
      },
    ],
    methods: [
      {
        name: 'aging_protocol',
        raw_value: '恒湿箱暗态老化（60% RH / 25 °C）',
        normalized_value: null,
        normalized_unit: null,
        unit: null,
        evidence_ids: ['ev-2'],
        review_status: 'pending',
      },
    ],
    variables: [
      {
        name: 't80_lifetime',
        raw_value: '450 h',
        normalized_value: 450,
        normalized_unit: 'h',
        unit: 'h',
        evidence_ids: ['ev-2'],
        review_status: 'pending',
        role: 'dependent',
        data_type: 'number',
      },
    ],
    conditions: [
      {
        name: 'temperature',
        raw_value: '25 °C',
        normalized_value: 25,
        normalized_unit: '°C',
        unit: '°C',
        evidence_ids: ['ev-2'],
        review_status: 'pending',
      },
      {
        name: 'humidity',
        raw_value: '60% RH',
        normalized_value: 60,
        normalized_unit: '%',
        unit: '%',
        evidence_ids: ['ev-2'],
        review_status: 'pending',
      },
    ],
    results: [
      {
        name: 't80',
        raw_value: '450 h',
        normalized_value: 450,
        normalized_unit: 'h',
        unit: 'h',
        evidence_ids: ['ev-2'],
        review_status: 'pending',
      },
    ],
    limitations: ['仅覆盖单一湿度水平'],
    evidence_ids: ['ev-2', 'ev-4'],
    review_status: 'needs_review',
    created_at: T0,
    updated_at: T1,
  },
];

function column(
  name: string,
  data_type: DatasetColumn['data_type'],
  unit: string | null,
  role: DatasetColumn['role'],
  missing_count = 0,
): DatasetColumn {
  return {
    name,
    display_name: name,
    data_type,
    unit,
    role,
    missing_count,
    review_status: 'pending',
  };
}

function dataset(fields: Partial<Dataset> & Pick<Dataset, 'id' | 'file_name' | 'row_count' | 'preview_rows' | 'summary'>): Dataset {
  return {
    schema_version: SCHEMA_VERSION,
    box_id: DEMO_BOX_ID,
    name: fields.file_name.replace(/\.[^.]+$/, ''),
    file_size_bytes: 0,
    format: 'csv',
    encoding: 'utf-8',
    delimiter: ',',
    column_count: fields.columns?.length ?? 0,
    data_ref: null,
    processing_status: 'completed',
    warnings: [],
    created_at: T0,
    updated_at: T1,
    columns: [],
    ...fields,
  };
}

export const seedDatasets: Dataset[] = [
  dataset({
    id: 'ds-comparable',
    file_name: 'perovskite_t80_60rh_25c.csv',
    row_count: 18,
    columns: [
      column('sample_id', 'text', null, 'identifier'),
      column('humidity_pct', 'number', '%', 'condition'),
      column('temperature_c', 'number', '°C', 'condition'),
      column('t80_h', 'number', 'h', 'dependent', 1),
      column('pce_pct', 'number', '%', 'dependent'),
    ],
    preview_rows: [
      { sample_id: 'L-01', humidity_pct: 60, temperature_c: 25, t80_h: 380, pce_pct: 20.2 },
      { sample_id: 'L-02', humidity_pct: 60, temperature_c: 25, t80_h: 402, pce_pct: 20.7 },
      { sample_id: 'L-03', humidity_pct: 60, temperature_c: 25, t80_h: 417, pce_pct: 21.1 },
      { sample_id: 'L-04', humidity_pct: 60, temperature_c: 25, t80_h: 436, pce_pct: 21.4 },
      { sample_id: 'L-05', humidity_pct: 60, temperature_c: 25, t80_h: 468, pce_pct: 22.0 },
    ],
    summary:
      '18 条记录；老化条件为 60% RH / 25 °C，与文献 2 一致，单位可统一为小时与百分比。',
  }),
  dataset({
    id: 'ds-mismatch',
    file_name: 'perovskite_t80_85c_20rh.csv',
    row_count: 12,
    columns: [
      column('sample_id', 'text', null, 'identifier'),
      column('humidity_pct', 'number', '%', 'condition'),
      column('temperature_c', 'number', '°C', 'condition'),
      column('t80_h', 'number', 'h', 'dependent'),
      column('pce_pct', 'number', '%', 'dependent'),
    ],
    preview_rows: [
      { sample_id: 'H-01', humidity_pct: 20, temperature_c: 85, t80_h: 2800, pce_pct: 17.8 },
      { sample_id: 'H-02', humidity_pct: 20, temperature_c: 85, t80_h: 2950, pce_pct: 18.0 },
      { sample_id: 'H-03', humidity_pct: 20, temperature_c: 85, t80_h: 3120, pce_pct: 18.3 },
      { sample_id: 'H-04', humidity_pct: 20, temperature_c: 85, t80_h: 3260, pce_pct: 18.5 },
      { sample_id: 'H-05', humidity_pct: 20, temperature_c: 85, t80_h: 3400, pce_pct: 18.6 },
    ],
    summary:
      '12 条记录；85 °C / 20% RH 的高温低湿条件，与文献的湿热老化条件不可直接合并。',
  }),
];

export const seedVariableMappings: VariableMapping[] = [
  {
    id: 'vm-t80',
    box_id: DEMO_BOX_ID,
    dataset_id: 'ds-comparable',
    column_name: 't80_h',
    standard_name: 'T80',
    dataset_unit: 'h',
    paper_variable_name: 'T80 lifetime',
    paper_unit: 'h',
    paper_id: 'paper-moisture',
    confidence: 0.94,
    review_status: 'confirmed',
  },
  {
    id: 'vm-pce',
    box_id: DEMO_BOX_ID,
    dataset_id: 'ds-comparable',
    column_name: 'pce_pct',
    standard_name: 'PCE',
    dataset_unit: '%',
    paper_variable_name: 'power conversion efficiency',
    paper_unit: '%',
    paper_id: 'paper-moisture',
    confidence: 0.9,
    review_status: 'confirmed',
  },
  {
    id: 'vm-rh',
    box_id: DEMO_BOX_ID,
    dataset_id: 'ds-comparable',
    column_name: 'humidity_pct',
    standard_name: '相对湿度',
    dataset_unit: '%',
    paper_variable_name: 'relative humidity',
    paper_unit: '%',
    paper_id: 'paper-moisture',
    confidence: 0.97,
    review_status: 'needs_review',
  },
  {
    id: 'vm-temp',
    box_id: DEMO_BOX_ID,
    dataset_id: 'ds-comparable',
    column_name: 'temperature_c',
    standard_name: '温度',
    dataset_unit: '°C',
    paper_variable_name: 'temperature',
    paper_unit: '°C',
    paper_id: 'paper-moisture',
    confidence: 0.95,
    review_status: 'needs_review',
  },
  {
    id: 'vm-t80-mismatch',
    box_id: DEMO_BOX_ID,
    dataset_id: 'ds-mismatch',
    column_name: 't80_h',
    standard_name: 'T80',
    dataset_unit: 'h',
    paper_variable_name: 'T80 lifetime',
    paper_unit: 'h',
    paper_id: 'paper-additive',
    confidence: 0.72,
    review_status: 'needs_review',
  },
];

export const seedCompatibility: CompatibilityResult[] = [
  {
    id: 'compat-comparable',
    schema_version: SCHEMA_VERSION,
    box_id: DEMO_BOX_ID,
    dataset_id: 'ds-comparable',
    paper_ids: ['paper-moisture'],
    comparability_status: 'comparable',
    items: [
      {
        dimension: 'meaning',
        user_value: 'T80 寿命（效率衰减到初始 80% 的时间）',
        paper_value: 'T80 lifetime（效率衰减到 80% 的时间）',
        verdict: 'match',
        reason: '两侧定义一致，均可按小时对齐。',
      },
      {
        dimension: 'unit',
        user_value: 'h',
        paper_value: 'h',
        verdict: 'match',
        reason: '单位相同，无需换算。',
      },
      {
        dimension: 'condition',
        user_value: '60% RH / 25 °C',
        paper_value: '60% RH / 25 °C',
        verdict: 'match',
        reason: '温湿度条件一致，均为暗态老化。',
      },
      {
        dimension: 'method',
        user_value: '恒湿箱暗态每 24 h 测量',
        paper_value: '恒湿箱暗态每 24 h 测量',
        verdict: 'match',
        reason: '测量频率与老化方式一致。',
      },
      {
        dimension: 'sample',
        user_value: '18 个样品',
        paper_value: '12 个器件',
        verdict: 'unknown',
        reason: '样本规模不同，但按均值合并拟合仍可接受。',
      },
    ],
    summary: '定义、单位与老化条件一致，可以合并做 T80 回归；样本规模差异需要在结论里注明。',
    created_at: '2026-11-18T10:05:00.000Z',
  },
  {
    id: 'compat-incompatible',
    schema_version: SCHEMA_VERSION,
    box_id: DEMO_BOX_ID,
    dataset_id: 'ds-mismatch',
    paper_ids: ['paper-additive', 'paper-moisture'],
    comparability_status: 'not_comparable',
    items: [
      {
        dimension: 'meaning',
        user_value: 'T80 寿命',
        paper_value: 'T80 lifetime',
        verdict: 'match',
        reason: '寿命定义一致。',
      },
      {
        dimension: 'unit',
        user_value: 'h',
        paper_value: 'h',
        verdict: 'match',
        reason: '单位相同。',
      },
      {
        dimension: 'condition',
        user_value: '20% RH / 85 °C',
        paper_value: '85% RH / 85 °C（文献 1）；60% RH / 25 °C（文献 2）',
        verdict: 'unknown',
        reason: '温湿度条件与文献均不同，寿命不可直接比较。',
      },
      {
        dimension: 'method',
        user_value: '高温低湿加速老化',
        paper_value: '湿热老化',
        verdict: 'unknown',
        reason: '老化机制可能不同，不能假定同一衰减路径。',
      },
      {
        dimension: 'sample',
        user_value: '12 个样品',
        paper_value: '12 + 12 个器件',
        verdict: 'unknown',
        reason: '样本结构不同，合并会混淆批次效应。',
      },
    ],
    summary:
      '温湿度条件与文献不一致，系统只做分开分析，不强行合并；如要比较，需要补充同条件实验或显式换算模型。',
    created_at: '2026-11-18T11:20:00.000Z',
  },
];

function comparabilityMetrics(
  items: CompatibilityItem[],
  evidence_ids: string[],
): AnalysisMetric[] {
  return items.map((item, index) => ({
    name: `comparability_${item.dimension}`,
    key: `${item.dimension}-${index}`,
    label: null,
    value: item.verdict,
    unit: null,
    dimension: item.dimension,
    user_value: item.user_value,
    paper_value: item.paper_value,
    verdict: item.verdict,
    reason: item.reason,
    evidence_ids,
  }));
}

const confirmationItems: CompatibilityItem[] = seedCompatibility[0].items.map((item) =>
  item.dimension === 'condition'
    ? {
        ...item,
        verdict: 'unknown' as const,
        reason: '数据集温度列为 25 °C，但论文未说明是否恒温控制；需要你确认能否视为同一条件。',
      }
    : item,
);

const COMPARABILITY_METHOD = '五维可比性检查（含义 / 单位 / 条件 / 方法 / 样本）';

export const seedAnalyses: AnalysisResult[] = [
  {
    id: 'ar-comparability-comparable',
    schema_version: SCHEMA_VERSION,
    box_id: DEMO_BOX_ID,
    title: '可比性检查：T80 定义与老化条件一致',
    analysis_type: 'comparability_check',
    dataset_ids: ['ds-comparable'],
    paper_ids: ['paper-moisture'],
    experiment_info_ids: [],
    variable_mappings: seedVariableMappings.filter(
      (mapping) => mapping.dataset_id === 'ds-comparable',
    ),
    comparability_status: 'comparable',
    method: COMPARABILITY_METHOD,
    summary: seedCompatibility[0].summary,
    metrics: comparabilityMetrics(seedCompatibility[0].items, ['ev-2', 'ev-4']),
    charts: [],
    limitations: ['样本规模存在差异，合并拟合时需在结论里注明。'],
    evidence_ids: ['ev-2', 'ev-4'],
    processing_status: 'completed',
    created_at: '2026-11-18T10:06:00.000Z',
  },
  {
    id: 'ar-comparability-confirm',
    schema_version: SCHEMA_VERSION,
    box_id: DEMO_BOX_ID,
    title: '可比性检查：条件与样本规模需确认',
    analysis_type: 'comparability_check',
    dataset_ids: ['ds-comparable'],
    paper_ids: ['paper-moisture'],
    experiment_info_ids: [],
    variable_mappings: seedVariableMappings.filter(
      (mapping) => mapping.dataset_id === 'ds-comparable',
    ),
    comparability_status: 'needs_confirmation',
    method: COMPARABILITY_METHOD,
    summary:
      '定义、单位与方法一致，但恒温控制方式和样本规模没有明确依据；确认前不进入合并拟合。',
    metrics: comparabilityMetrics(confirmationItems, ['ev-2', 'ev-4']),
    charts: [],
    limitations: ['待确认项只影响合并拟合，不阻断单独查看本数据集结果。'],
    evidence_ids: ['ev-2', 'ev-4'],
    processing_status: 'completed',
    created_at: '2026-11-18T10:07:00.000Z',
  },
  {
    id: 'ar-comparability-incompatible',
    schema_version: SCHEMA_VERSION,
    box_id: DEMO_BOX_ID,
    title: '可比性检查：温湿度条件不一致',
    analysis_type: 'comparability_check',
    dataset_ids: ['ds-mismatch'],
    paper_ids: ['paper-additive', 'paper-moisture'],
    experiment_info_ids: [],
    variable_mappings: seedVariableMappings.filter(
      (mapping) => mapping.dataset_id === 'ds-mismatch',
    ),
    comparability_status: 'not_comparable',
    method: COMPARABILITY_METHOD,
    summary: seedCompatibility[1].summary,
    metrics: comparabilityMetrics(seedCompatibility[1].items, ['ev-1', 'ev-2']),
    charts: [],
    limitations: ['不可比不阻断保存与查看；若要比较，需要补充同条件实验或显式换算模型。'],
    evidence_ids: ['ev-1', 'ev-2'],
    processing_status: 'completed',
    created_at: '2026-11-18T11:21:00.000Z',
  },
  {
    id: 'ar-fit',
    schema_version: SCHEMA_VERSION,
    box_id: DEMO_BOX_ID,
    title: '合并数据对数线性回归：log10(T80) ~ 初始 PCE',
    analysis_type: 'curve_fit',
    dataset_ids: ['ds-comparable'],
    paper_ids: ['paper-moisture'],
    experiment_info_ids: [],
    variable_mappings: seedVariableMappings.filter((mapping) => mapping.dataset_id === 'ds-comparable'),
    comparability_status: 'comparable',
    method: '合并数据对数线性回归：log10(T80) ~ 初始 PCE',
    summary: '在相同老化条件下，初始 PCE 与 log10(T80) 呈较弱正相关（R²=0.81）。',
    metrics: [
      { name: 'n', label: '样本数', value: 19, unit: null },
      { name: 'r2', label: 'R²', value: 0.81, unit: null },
      { name: 'slope', label: '斜率', value: 28.6, unit: null },
      { name: 'intercept', label: '截距', value: -128.4, unit: null },
    ],
    charts: [
      {
        kind: 'scatter',
        title: '初始 PCE 与 T80 寿命',
        x_label: '初始 PCE',
        y_label: 'T80 寿命',
        x_unit: '%',
        y_unit: 'h',
        series: [
          {
            key: 'literature',
            label: '文献（paper-moisture）',
            points: [{ x: 19.1, y: 450 }],
          },
          {
            key: 'lab',
            label: '本实验室（18 条）',
            points: [
              { x: 20.2, y: 380 },
              { x: 20.7, y: 402 },
              { x: 21.1, y: 417 },
              { x: 21.4, y: 436 },
              { x: 22.0, y: 468 },
              { x: 21.7, y: 495 },
              { x: 22.3, y: 506 },
              { x: 22.6, y: 520 },
            ],
          },
        ],
        note: '两条序列在相同老化条件下绘制；x 轴为初始效率，不参与寿命定义。',
      },
    ],
    limitations: ['仅覆盖 60% RH / 25 °C，外推到其他温湿度需谨慎。'],
    evidence_ids: ['ev-2'],
    processing_status: 'completed',
    created_at: '2026-11-18T10:12:00.000Z',
  },
  {
    id: 'ar-separate',
    schema_version: SCHEMA_VERSION,
    box_id: DEMO_BOX_ID,
    title: '分开拟合（条件不一致，不合并）',
    analysis_type: 'separate_analysis',
    dataset_ids: ['ds-mismatch'],
    paper_ids: ['paper-additive', 'paper-moisture'],
    experiment_info_ids: [],
    variable_mappings: seedVariableMappings.filter((mapping) => mapping.dataset_id === 'ds-mismatch'),
    comparability_status: 'not_comparable',
    method: '分开拟合（条件不一致，不合并）',
    summary: '温湿度条件不一致，本结果只描述本实验室高温低湿数据，不与文献合并。',
    metrics: [
      { name: 'n', label: '样本数', value: 12, unit: null },
      { name: 'r2', label: 'R²', value: 0.87, unit: null },
      { name: 'slope', label: '斜率', value: 1650, unit: null },
      { name: 'intercept', label: '截距', value: -26500, unit: null },
    ],
    charts: [
      {
        kind: 'scatter',
        title: '高温低湿条件下的 PCE 与 T80',
        x_label: '初始 PCE',
        y_label: 'T80 寿命',
        x_unit: '%',
        y_unit: 'h',
        series: [
          {
            key: 'lab-mismatch',
            label: '本实验室（85 °C / 20% RH）',
            points: [
              { x: 17.8, y: 2800 },
              { x: 18.0, y: 2950 },
              { x: 18.3, y: 3120 },
              { x: 18.5, y: 3260 },
              { x: 18.6, y: 3400 },
            ],
          },
        ],
        note: '条件不一致，图中只画本实验室数据，不与文献合并。',
      },
    ],
    limitations: [
      '与文献的温湿度条件不同，未合并拟合。',
      '结论只能描述高温低湿条件下的趋势。',
    ],
    evidence_ids: ['ev-1'],
    processing_status: 'completed',
    created_at: '2026-11-18T11:26:00.000Z',
  },
];

export const seedMessages: QARecord[] = [
  {
    id: 'qa-1',
    schema_version: SCHEMA_VERSION,
    box_id: DEMO_BOX_ID,
    question: '三篇论文里，湿热老化条件下的 T80 寿命分别是多少？',
    answer:
      '文献 1 在 85 °C / 85% RH 下 T80 约 1,200 小时（PEAI 组）；文献 2 在 25 °C / 60% RH 下 T80 约 450 小时。两者老化条件不同，不能直接比较数值大小。第三篇为扫描件，正文解析失败，暂无数据。',
    answer_type: 'experiment_extraction',
    citations: [
      {
        evidence_id: 'ev-1',
        paper_id: 'paper-additive',
        quote: seedEvidence[0].text,
        page_start: 1,
        relevance: 0.92,
      },
      {
        evidence_id: 'ev-2',
        paper_id: 'paper-moisture',
        quote: seedEvidence[1].text,
        page_start: 1,
        relevance: 0.88,
      },
    ],
    processing_status: 'partial',
    error: null,
    warnings: ['第 3 篇论文解析失败，结论未覆盖其数据。'],
    created_at: T1,
    completed_at: T1,
  },
  {
    id: 'qa-2',
    schema_version: SCHEMA_VERSION,
    box_id: DEMO_BOX_ID,
    question: '两篇论文的老化条件可以直接比较吗？',
    answer:
      '不能直接比较：文献 1 为 85 °C / 85% RH，文献 2 为 25 °C / 60% RH。只有文献 2 与本实验室 60% RH / 25 °C 数据条件一致，文献 1 需要换算或分开分析。',
    answer_type: 'paper_comparison',
    citations: [
      {
        evidence_id: 'ev-1',
        paper_id: 'paper-additive',
        quote: seedEvidence[0].text,
        page_start: 1,
        relevance: 0.9,
      },
      {
        evidence_id: 'ev-2',
        paper_id: 'paper-moisture',
        quote: seedEvidence[1].text,
        page_start: 1,
        relevance: 0.86,
      },
    ],
    processing_status: 'completed',
    error: null,
    warnings: [],
    created_at: '2026-11-18T15:02:00.000Z',
    completed_at: '2026-11-18T15:02:04.000Z',
  },
  {
    id: 'qa-3',
    schema_version: SCHEMA_VERSION,
    box_id: DEMO_BOX_ID,
    question: '把三篇论文的样本量都列出来。',
    answer: null,
    answer_type: 'experiment_extraction',
    citations: [],
    processing_status: 'failed',
    error: {
      code: 'LLM_TIMEOUT',
      message: '模型侧等待超时，本次回答没有生成。可以缩小问题范围后重试。',
      details: null,
      retryable: true,
    },
    warnings: [],
    created_at: '2026-11-18T15:08:00.000Z',
    completed_at: null,
  },
  {
    id: 'qa-4',
    schema_version: SCHEMA_VERSION,
    box_id: DEMO_BOX_ID,
    question: '这批器件的铅泄漏量是多少？',
    answer:
      '盒内资料没有铅泄漏量的测量数据，无法给出数值。可以补充相关表征论文或上传实验数据后再问。',
    answer_type: 'box_qa',
    citations: [],
    processing_status: 'completed',
    error: null,
    warnings: ['没有找到可核对的引用，回答仅说明资料缺口。'],
    created_at: '2026-11-18T15:15:00.000Z',
    completed_at: '2026-11-18T15:15:03.000Z',
  },
];
