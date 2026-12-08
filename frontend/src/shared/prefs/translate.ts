import { DE } from './de';

/** Fills `{name}` placeholders from `vars`. */
export const fill = (text: string, vars?: Record<string, string | number>) =>
  vars ? text.replace(/\{(\w+)\}/g, (_, k: string) => String(vars[k] ?? '')) : text;

/** Translates outside React (API helpers, mappers) using the language the document is currently in. */
export const translate = (text: string, vars?: Record<string, string | number>) =>
  fill(document.documentElement.lang === 'de' ? DE[text] ?? text : text, vars);
