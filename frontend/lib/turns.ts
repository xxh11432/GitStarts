import type { ChatPayloadMessage } from './chat';
import { exampleRequirement, rankExamples } from './guest-showcase';
import {
  MatchError,
  saveIdeaConditions,
  streamMatch,
  type MatchCandidate,
  type MatchDone,
  type MatchStage,
  type Requirement,
} from '@match';

export const modeLabels = { auto: '自动识别', match: '精准匹配', chat: '自由追问' };
export type Mode = keyof typeof modeLabels;

export function resolveMode(mode: Mode, text: string) {
  if (mode !== 'auto') return mode;
  if (/^(它|这几|上面|其中|第[一二三四\d]|哪个|怎么|如何|为什么|解释|对比)/.test(text.trim())) return 'chat';
  return /选型|匹配|找|推荐|替代|开源|项目|仓库|自托管|部署|协议|许可|docker|rag|mcp/i.test(text)
    ? 'match' : 'chat';
}

export interface MatchTurn {
  requirement?: Requirement;
  candidates: MatchCandidate[];
  ideaId?: number | null;
  done?: MatchDone;
  stage?: MatchStage;
  error?: string;
  unauthorized?: boolean;
}

// 只把匹配摘要作为历史消息携带，最后一条仍是本轮原文，供服务端保存和重试去重。
export function chatHistory(base: (ChatPayloadMessage & { match?: MatchTurn })[], text: string) {
  const history: ChatPayloadMessage[] = [];
  for (const { role, content, match } of base) {
    if (match?.done && match.requirement) {
      const { must, should, exclude } = match.requirement;
      const conditions = (items: typeof must) => items.filter((c) => c.enabled !== false)
        .map((c) => `${c.key}=${c.value}`).join('、');
      const names = match.candidates.map((c) => c.repo.fullName).join('、');
      history.push({
        role, content: `匹配候选：${names || '无'}。硬条件：${conditions(must)}。偏好：${conditions(should)}。排除：${exclude.join('、')}。`.slice(0, 8000),
      });
    } else if (content.trim()) {
      history.push({ role, content: content.slice(0, 8000) });
    }
  }
  history.push({ role: 'user', content: text });
  return history.slice(-40);
}

export async function runMatch({
  authenticated, text, ideaId, structured, signal, update,
}: {
  authenticated: boolean;
  text: string;
  ideaId?: number | null;
  structured?: Requirement;
  signal: AbortSignal;
  update: (turn: MatchTurn) => void;
}) {
  let turn: MatchTurn = { candidates: [], stage: 'filtering', ideaId };
  const patch = (changes: Partial<MatchTurn>) => {
    signal.throwIfAborted();
    turn = { ...turn, ...changes };
    update(turn);
  };

  if (!authenticated) {
    const requirement = structured ?? exampleRequirement();
    // 演示与真实流共用进度显示，停止后不再发布下一阶段。
    for (const stage of ['retrieving', 'reranking'] as const) {
      await new Promise((resolve) => setTimeout(resolve, 200));
      patch({ stage, requirement });
    }
    await new Promise((resolve) => setTimeout(resolve, 200));
    const candidates = rankExamples(requirement);
    patch({ candidates, stage: undefined, done: { total: candidates.length, cached: false, tookMs: 0 } });
    return;
  }

  if (structured && ideaId) {
    await saveIdeaConditions(ideaId, structured, { signal, redirectOnUnauthorized: false });
  }
  await streamMatch(
    structured ? { ideaId, structured } : { rawText: text },
    {
      onParsed: (requirement, id) => patch({ requirement, ideaId: id ?? ideaId }),
      onStatus: (stage) => patch({ stage }),
      onCandidate: (candidate) => patch({ candidates: [...turn.candidates, candidate] }),
      onDone: (done) => patch({ done, stage: undefined, ideaId: done.ideaId ?? turn.ideaId }),
      onError: ({ message, code }) => { throw new MatchError(message, code); },
    },
    signal,
    { redirectOnUnauthorized: false },
  );
  if (!turn.done) throw new MatchError('匹配连接已中断，请重试');
}
