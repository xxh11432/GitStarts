import type { CompareResultView } from './compare';
import type { ConditionStatus, MatchCandidate, MatchCondition, Requirement } from '@match';
import type { Repo } from './types';

// 离线演示快照。分数、片段和元数据只用来展示交互，不参与线上检索。
const projects = [
  {
    fullName: 'infiniflow/ragflow', language: 'Python', license: 'Apache-2.0', stars: 68000,
    positioning: '面向复杂文档的 RAG 引擎', tech_stack: 'Python · Elasticsearch',
    features: '解析表格与图文混排文档，按来源回溯答案', extensibility: '按文档类型配置解析模板',
    risks: '批量解析前需评估内存和索引空间', chinese: true, semantic: 0.96, days: 3,
  },
  {
    fullName: 'labring/FastGPT', language: 'TypeScript', license: 'FastGPT License', stars: 24000,
    positioning: '团队知识库问答与工作流', tech_stack: 'TypeScript · MongoDB',
    features: '编排知识检索与对话节点，支持多轮问答', extensibility: '通过 HTTP 节点接入已有服务',
    risks: '对外提供服务前需核对授权范围', chinese: true, semantic: 0.92, days: 7,
  },
  {
    fullName: 'langgenius/dify', language: 'Python', license: 'Dify License', stars: 115000,
    positioning: '低代码 AI 应用平台', tech_stack: 'Python · TypeScript · PostgreSQL',
    features: '组合知识库、模型与工具，发布对话应用', extensibility: '插件与工作流 API',
    risks: '多租户场景需单独核对许可条款', chinese: undefined, semantic: 0.9, days: 2,
  },
  {
    fullName: 'Mintplex-Labs/anything-llm', language: 'JavaScript', license: 'MIT', stars: 42000,
    positioning: '小团队本地文档助手', tech_stack: 'JavaScript · SQLite',
    features: '按工作区隔离资料，连接本地模型', extensibility: '切换向量库与模型提供方',
    risks: '多人共用时需验证权限隔离', chinese: undefined, semantic: 0.82, days: 14,
  },
];

type Project = typeof projects[number];
export const exampleRepos = projects.slice(0, 3).map((project) => project.fullName);
export const exampleGoal = '为团队选择可使用 Docker 自托管的中文知识库';
export const exampleNotice = '离线示例数据 · 登录后调用实时 AI 检索';

export function exampleRequirement(): Requirement {
  return {
    goal: exampleGoal,
    must: [{ key: 'self_hosted', value: 'docker' }, { key: 'chinese_fulltext', value: true }],
    should: [{ key: 'license', value: ['MIT', 'Apache-2.0'] }],
    exclude: [],
  };
}

function toRepo(project: Project): Repo {
  const { fullName, language, license, stars, positioning, features } = project;
  const [owner, name] = fullName.split('/');
  return {
    id: -(projects.indexOf(project) + 1), owner, name, fullName, language, license, stars,
    description: positioning, repoSummary: features, topics: ['rag'], forks: 0, watchers: 0, openIssues: 0,
  };
}

function check(project: Project, { key, value }: MatchCondition): ConditionStatus {
  const values = String(value).toLowerCase().split(/[,，/]/).map((v) => v.trim()).filter(Boolean);
  if (!values.length) return 'unknown';
  const test = (ok: boolean) => ok ? 'hit' : 'miss';
  switch (key) {
    case 'language':
    case 'license':
      return test(values.includes(project[key].toLowerCase()));
    case 'self_hosted':
      return values.some((v) => ['docker', 'true', '是'].includes(v)) ? 'hit'
        : values.includes('false') ? 'miss' : 'unknown';
    case 'chinese_fulltext':
      return project.chinese === undefined || !['true', 'false'].includes(values[0])
        ? 'unknown' : test(String(project.chinese) === values[0]);
    case 'min_stars':
      return Number.isFinite(Number(value)) ? test(project.stars >= Number(value)) : 'unknown';
    case 'active_within_days':
      return Number.isFinite(Number(value)) ? test(project.days <= Number(value)) : 'unknown';
    case 'platform':
      return values.includes('linux') ? 'hit' : 'unknown';
    case 'category':
      return values.some((v) => ['rag', '知识库'].includes(v)) ? 'hit' : 'unknown';
    case 'open_source':
      return ['Apache-2.0', 'MIT'].includes(project.license) ? test(values.includes('true')) : 'unknown';
    default:
      return 'unknown';
  }
}

export function rankExamples(requirement: Requirement): MatchCandidate[] {
  const active = [...requirement.must, ...requirement.should].filter((item) => item.enabled !== false);
  return projects.map((project) => {
    let hits = 0;
    let total = 0;
    let penalty = 0;
    const conditions = active.map((condition) => {
      const { key, value, weight = 1 } = condition;
      const status = check(project, condition);
      const required = requirement.must.includes(condition);
      const points = weight * (required ? 2 : 1);
      total += points;
      if (status === 'hit') hits += points;
      if (required && status === 'miss') penalty += 0.12;
      return { key, value, status };
    });
    const coverage = total ? hits / total : 0;
    const fit = Math.max(0, (total ? project.semantic * 0.55 + coverage * 0.45 : project.semantic) - penalty);
    return {
      repo: toRepo(project), fit, conditions,
      breakdown: { semantic: project.semantic, coverage, maintenance: 1 - project.days / 30 },
      reasons: [project.features], risks: [project.risks],
      evidence: [{ section: '示例 · 功能', snippet: `演示摘要（非 README 原文） · ${project.features}。` }],
    };
  }).filter(({ repo }) => !requirement.exclude.some((word) =>
    [repo.fullName, repo.description, repo.repoSummary, repo.language, repo.license].join(' ')
      .toLowerCase().includes(word.toLowerCase()),
  )).sort((a, b) => b.fit - a.fit);
}

const dimensions = [
  { key: 'positioning', label: '定位与适用场景' },
  { key: 'tech_stack', label: '技术栈与依赖' },
  { key: 'deploy', label: '部署与运维成本' },
  { key: 'features', label: '能力覆盖' },
  { key: 'license', label: '许可证与商用限制' },
  { key: 'activity', label: '活跃度与社区' },
  { key: 'extensibility', label: '扩展性与二次开发' },
  { key: 'risks', label: '主要风险与坑' },
] as const;

export function exampleComparison(repos: string[]): CompareResultView {
  const selected = repos.flatMap((name) => projects.filter((p) => p.fullName.toLowerCase() === name.toLowerCase()));
  // 对任意输入保留编辑列表，不把样例结论套在无数据的仓库上。
  const examples = selected.length >= 2 ? selected : projects.slice(0, 3);
  return {
    schemaVersion: 'example', generatedAt: '', dimensions: [...dimensions], repos: examples.map(toRepo),
    cells: examples.flatMap((project) => dimensions.map(({ key, label }) => {
      const value = key === 'activity' ? `示例快照前 ${project.days} 天有提交`
        : key === 'deploy' ? '支持 Docker 自托管' : project[key];
      const detail = key === 'positioning' ? project.features : value;
      return {
        dimensionKey: key, repoKey: project.fullName, value, confidence: 0,
        evidence: [{ section: label, snippet: `演示摘要（非仓库原文） · ${project.positioning}，${detail}。` }],
      };
    })),
    verdict: {
      recommended: [],
      reasons: examples.map((p) => `${p.fullName} · ${p.features}。`),
      caveats: ['示例只展示对比方法，未实际读取仓库。请用同一批文档实测检索效果，并核对部署要求与许可。'],
    },
  };
}
