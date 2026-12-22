import { describe, expect, it } from '@jest/globals';
import { findInjuryCodes } from './injuryCodes';

const knee = { code: 'S83.5', title: 'Растяжение, разрыв и перенапряжение крестообразной связки коленного сустава' };
const catalog = [{ code: 'S83.2', title: 'Разрыв мениска свежий' }, knee];

describe('ICD-10 injury search', () => {
  it.each(['пкс', 'ЗКС', 'ACL', 'LCP', 'крестообр разрыв', 's83.5', 'S835', ' С83.5 '])('%s', query => {
    expect(findInjuryCodes(catalog, query)).toEqual([knee]);
  });
  it('does not silently reinterpret an incorrect code', () => {
    expect(findInjuryCodes(catalog, 'S3.85')).toEqual([]);
    expect(findInjuryCodes(catalog, 'S83')).toEqual(catalog);
  });
});
