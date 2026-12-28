export const COMPARE_STORAGE_KEY = 'gitstars:compare-repos:v2';
const LEGACY_STORAGE_KEY = 'gitstars:compare-repos';
export const BASKET_CHANGE_EVENT = 'gitstars:basket-change';
export const BASKET_OPEN_EVENT = 'gitstars:basket-open';
export const BASKET_LIMIT = 4;

let cachedBasket: string[] | null = null;
let storageListenerAttached = false;

function sanitizeBasket(value: unknown): string[] {
  if (!Array.isArray(value)) {
    return [];
  }
  return Array.from(
    new Set(
      value.filter(
        (item): item is string => typeof item === 'string' && /^[\w.-]+\/[\w.-]+$/.test(item),
      ),
    ),
  ).slice(-BASKET_LIMIT);
}

function attachStorageListener() {
  if (storageListenerAttached || typeof window === 'undefined') {
    return;
  }
  storageListenerAttached = true;
  window.addEventListener('storage', (event) => {
    if (!event.key || event.key === COMPARE_STORAGE_KEY || event.key === LEGACY_STORAGE_KEY) {
      cachedBasket = null;
      window.dispatchEvent(new Event(BASKET_CHANGE_EVENT));
    }
  });
}

export function readBasket(): string[] {
  if (typeof window === 'undefined') {
    return [];
  }
  attachStorageListener();
  if (cachedBasket !== null) {
    return cachedBasket;
  }
  try {
    let raw = window.localStorage.getItem(COMPARE_STORAGE_KEY);
    if (raw === null) {
      const legacy = window.localStorage.getItem(LEGACY_STORAGE_KEY);
      if (legacy !== null) {
        const migrated = sanitizeBasket(JSON.parse(legacy));
        window.localStorage.setItem(COMPARE_STORAGE_KEY, JSON.stringify(migrated));
        window.localStorage.removeItem(LEGACY_STORAGE_KEY);
        cachedBasket = migrated;
        return migrated;
      }
      cachedBasket = [];
      return cachedBasket;
    }
    cachedBasket = sanitizeBasket(JSON.parse(raw));
    return cachedBasket;
  } catch {
    cachedBasket = [];
    return cachedBasket;
  }
}

function writeBasket(repos: string[], expandDock = false): string[] {
  const merged = sanitizeBasket(repos);
  cachedBasket = merged;
  if (typeof window !== 'undefined') {
    try {
      window.localStorage.setItem(COMPARE_STORAGE_KEY, JSON.stringify(merged));
    } catch {
      // 隐私模式下忽略写入失败，仅保留内存状态
    }
    window.dispatchEvent(new Event(BASKET_CHANGE_EVENT));
    if (expandDock && merged.length > 0) {
      window.dispatchEvent(new Event(BASKET_OPEN_EVENT));
    }
  }
  return merged;
}

/** 合并加入对比篮，最多保留 4 个；返回合并后的列表。 */
export function addReposToBasket(repos: string[]): string[] {
  return writeBasket([...readBasket(), ...repos], true);
}

/** 单个仓库加入/移出对比篮，返回是否已在篮中。 */
export function toggleRepoInBasket(fullName: string): boolean {
  const current = readBasket();
  const exists = current.includes(fullName);
  writeBasket(
    exists ? current.filter((item) => item !== fullName) : [...current, fullName],
    !exists,
  );
  return !exists;
}

export function removeRepoFromBasket(fullName: string): string[] {
  return writeBasket(readBasket().filter((item) => item !== fullName));
}

export function clearBasket(): string[] {
  return writeBasket([]);
}

/** 跳到对比工作台；仓库列表放在 URL 上，避免依赖旧缓存。 */
export function compareHref(repos: string[], ideaId?: number | null): string {
  const params = new URLSearchParams({ repos: repos.join(',') });
  if (ideaId) {
    params.set('ideaId', String(ideaId));
  }
  return `/compare?${params.toString()}`;
}
