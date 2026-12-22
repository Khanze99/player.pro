import type { InjuryCode } from "@/types/availability";

const aliases: Record<string, string> = {
  'S83.5': 'пкс зкс acl pcl lca lcp',
};

export function findInjuryCodes(catalog: InjuryCode[], query: string): InjuryCode[] {
  const text = query.trim().toLowerCase().replace(/ё/g, 'е');
  if (text.length < 2) return [];
  const code = text.toUpperCase().replace(/^С/, 'S').replace(/^Т/, 'T');
  if (/^[ST]\d/.test(code)) {
    if (!/^[ST](?:\d{1,4}|\d{2}\.\d{0,2})$/.test(code)) return [];
    return catalog.filter(item => item.code.replace('.', '').startsWith(code.replace('.', '')));
  }
  const terms = text.split(/\s+/);
  return catalog.filter(item => {
    const name = item.title.toLowerCase().replace(/ё/g, 'е') + ' ' + (aliases[item.code] ?? '');
    return terms.every(term => name.includes(term));
  });
}
