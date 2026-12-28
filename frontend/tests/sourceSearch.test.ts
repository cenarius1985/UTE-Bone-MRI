import { describe, expect, it } from 'vitest';
import { searchPage } from '../src/components/admin/segmentacion/SourceSearch';

const rows = Array.from({length: 26}, (_, i) => `S${i} Tibía 2026-06 ${i%2 ? 'SENSE' : 'CS'}`);
const find = (query: string, page = 1, size = 12) => searchPage(rows, r => r, query, page, size);

describe('source search', () => {
  it('finds rows across pages with multiple terms and accents', () => {
    expect(find('  sense TIBIA   s25 ').rows).toEqual([rows[25]]);
    expect(find('2026-06 cs').total).toBe(13);
  });
  it('keeps order and clamps the page after the list shrinks', () => {
    expect(find('', 2).rows).toEqual(rows.slice(12,24));
    expect(find('', 9).rows).toEqual(rows.slice(24));
    expect(find('S25',3).current).toBe(1);
    expect(find('',2,6).rows).toEqual(rows.slice(6,12));
  });
  it('handles empty matches', () => {
    expect(find('absent')).toMatchObject({total:0,rows:[],current:1});
  });
});
