import { useSearchParams } from 'react-router-dom';

/** A filter kept in the URL (?key=value), so a link can open a list already filtered. Unknown values read as "no filter" (''). */
export function useUrlFilter<T extends string>(key: string, allowed: readonly T[]): [T | '', (value: T | '') => void] {
  const [params, setParams] = useSearchParams();
  const raw = params.get(key);
  const value = allowed.find((a) => a === raw) ?? '';
  const set = (next: T | '') =>
    setParams(
      (prev) => {
        const sp = new URLSearchParams(prev);
        if (next) sp.set(key, next);
        else sp.delete(key);
        return sp;
      },
      { replace: true },
    );
  return [value, set];
}
