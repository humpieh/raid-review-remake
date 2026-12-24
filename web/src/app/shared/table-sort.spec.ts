import { compareValues, sizeOf } from './table-sort';

describe('table sorting', () => {
  it('puts numbers in order of size and words alphabetically, with what is missing as the least', () => {
    expect(compareValues(2, 10)).toBeLessThan(0);
    expect(compareValues('Anna', 'Bob')).toBeLessThan(0);
    expect(compareValues(null, 0)).toBeLessThan(0);
    expect(compareValues(undefined, -1)).toBe(0);
    expect(compareValues('10', '9')).toBeLessThan(0);   // two words: alphabetical, so 10 before 9, as the old pages do
  });

  it('reads sizes the pages show as numbers', () => {
    expect(sizeOf('1.2M')).toBe(1_200_000);
    expect(sizeOf('340K')).toBe(340_000);
    expect(sizeOf('2.7')).toBeCloseTo(2.7);
    expect(sizeOf('12,345')).toBe(12_345);
    expect(sizeOf('—')).toBeNull();
    expect(sizeOf(null)).toBeNull();
  });
});
