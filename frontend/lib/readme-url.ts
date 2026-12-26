/** Validate the raw path before URL parsing can normalize away traversal. */
export function readmeUrl(fullName: string, source?: string | null): string {
  const fallback = 'https://github.com/' + fullName + '#readme';
  if (!source || !/^https:\/\/github\.com\//i.test(source) || /[\\\s\x00-\x1f]/.test(source)) return fallback;
  const path = source.split(/[?#]/, 1)[0];
  if (/%(?:25|2f|5c|00)/i.test(path)) return fallback;
  try {
    const parts = decodeURIComponent(path).split('/').slice(3);
    if (parts.some((part) => part === '.' || part === '..')) return fallback;
    if (parts.slice(0, 2).join('/').toLowerCase() !== fullName.toLowerCase()) return fallback;
    const url = new URL(source);
    if (parts.slice(2).every((part) => !part) && !url.hash) url.hash = 'readme';
    return url.href;
  } catch {
    return fallback;
  }
}
