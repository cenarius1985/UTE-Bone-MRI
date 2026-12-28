'use client';

import { useState } from 'react';

const fold = (text: string) => text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();

export function searchPage<T>(items: T[], describe: (row: T) => string, query: string, page: number, size: number) {
  const words = fold(query).split(/\s+/).filter(Boolean);
  const matches = words.length ? items.filter(row => {
    const text = fold(describe(row));
    return words.every(word => text.includes(word));
  }) : items;
  const pages = Math.max(1, Math.ceil(matches.length / size));
  const current = Math.min(pages, Math.max(1, page));
  const start = (current - 1) * size;
  return { rows: matches.slice(start, start + size), total: matches.length, pages, current, start };
}

export function useSourceSearch<T>(items: T[], describe: (row: T) => string) {
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(12);
  const {rows, ...counts} = searchPage(items, describe, query, page, size);
  function search(value: string) { setQuery(value); setPage(1); }
  return {rows, search, controls: {
    ...counts, query, size, search, setPage, resize: (n: number) => { setSize(n); setPage(1); },
  }};
}

type Props = ReturnType<typeof useSourceSearch>['controls'] & {
  label: string;
  lang: 'es' | 'en';
  selected?: string | null;
};

export function SourceSearch({label, lang, selected, query, search, size, resize, current, pages, total, start, setPage}: Props) {
  const es = lang === 'es';
  const control = 'rounded-md border border-gray-300 bg-white px-2 py-1.5 text-sm dark:border-navy-600 dark:bg-navy-800 disabled:opacity-40';
  return (
    <div role="group" aria-label={label} className="mb-2 space-y-1 text-navy-700 dark:text-white">
      <div className="flex flex-wrap items-center gap-2">
        <input type="search" aria-label={label} placeholder={label} value={query}
          onChange={e => search(e.target.value)} className={control + ' min-w-0 basis-64 grow'} />
        {query && <button type="button" className={control} onClick={() => search('')}>{es ? 'Limpiar' : 'Clear'}</button>}
        <select aria-label={es ? 'Elementos por página' : 'Items per page'} className={control}
          value={size} onChange={e => resize(Number(e.target.value))}>
          {[6,12,24,48].map(n => <option key={n} value={n}>{n} {es ? 'por página' : 'per page'}</option>)}
        </select>
        <span role="status" className="text-sm">
          {total ? `${start+1}–${Math.min(start+size,total)} ${es ? 'de' : 'of'} ${total}`
            : es ? 'Sin coincidencias' : 'No matches'}
        </span>
        {pages > 1 && <>
          <button type="button" className={control} disabled={current===1} onClick={() => setPage(current-1)}>{es ? 'Anterior' : 'Previous'}</button>
          <select className={control} aria-label={es ? 'Página' : 'Page'} value={current} onChange={e => setPage(Number(e.target.value))}>
            {Array.from({length:pages}, (_,i) => <option key={i} value={i+1}>{i+1} / {pages}</option>)}
          </select>
          <button type="button" className={control} disabled={current===pages} onClick={() => setPage(current+1)}>{es ? 'Siguiente' : 'Next'}</button>
        </>}
      </div>
      {selected && <p className="break-all text-xs">{es ? 'Selección actual' : 'Current selection'} · {selected}</p>}
    </div>
  );
}
