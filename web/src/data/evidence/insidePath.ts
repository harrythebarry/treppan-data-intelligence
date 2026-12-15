/**
 * A link sent with a record, when it is a path inside Brain or this app; null for anything else (another host, a
 * scheme such as `javascript:`), which is then drawn as plain text.
 */
export function insidePath(link: string | undefined | null): string | null {
  /* One leading slash, and nothing a browser would read as another host or drop before reading it. */
  if (!link || !/^\/(?![/\\])[^\\\s]*$/.test(link)) return null;
  for (let i = 0; i < link.length; i += 1) if (link.charCodeAt(i) < 32 || link.charCodeAt(i) === 127) return null;
  const here = new URL('http://inside.invalid');
  try {
    const to = new URL(link, here);
    return to.origin === here.origin ? `${to.pathname}${to.search}${to.hash}` : null;
  } catch {
    return null;
  }
}
