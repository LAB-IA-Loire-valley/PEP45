import { useCallback, useEffect, useRef, useState } from "react";
import type { PageResult } from "../api";
import { messageFrom } from "../jobs/useJobTracking";
export function usePagedSearch<T extends { id: string }>(
  fetcher: (
    query: string,
    cursor: string | null,
    signal: AbortSignal,
  ) => Promise<PageResult<T>>,
  query: string,
  version = 0,
) {
  const [items, setItems] = useState<T[]>([]),
    [cursor, setCursor] = useState<string | null>(null),
    [loading, setLoading] = useState(true),
    [error, setError] = useState(""),
    [hasMore, setHasMore] = useState(false);
  const current = useRef<AbortController | null>(null),
    busy = useRef(false);
  const run = useCallback(
    async (cursor: string | null, reset = false) => {
      if (busy.current && !reset) return;
      current.current?.abort();
      const abort = new AbortController();
      current.current = abort;
      busy.current = true;
      setLoading(true);
      setError("");
      try {
        const result = await fetcher(query, cursor, abort.signal);
        if (abort.signal.aborted) return;
        setItems((old) => {
          const map = new Map(
            (reset ? [] : old).map((item) => [item.id, item]),
          );
          result.items.forEach((item) => map.set(item.id, item));
          return [...map.values()];
        });
        setCursor(result.next_cursor);
        setHasMore(!!result.next_cursor);
      } catch (e) {
        if (!abort.signal.aborted) setError(messageFrom(e));
      } finally {
        if (!abort.signal.aborted) {
          busy.current = false;
          setLoading(false);
        }
      }
    },
    [fetcher, query],
  );
  useEffect(() => {
    setItems([]);
    setCursor(null);
    setHasMore(false);
    void run(null, true);
    return () => current.current?.abort();
  }, [run, version]);
  const more = useCallback(() => void run(cursor), [cursor, run]);
  const patch = useCallback(
    (id: string, update: Partial<T>) =>
      setItems((items) =>
        items.map((item) => (item.id === id ? { ...item, ...update } : item)),
      ),
    [],
  );
  const remove = useCallback(
    (id: string) => setItems((items) => items.filter((item) => item.id !== id)),
    [],
  );
  return { items, loading, error, hasMore, more, patch, remove };
}
export function LoadMore({
  loading,
  error,
  hasMore,
  onMore,
}: {
  loading: boolean;
  error: string;
  hasMore: boolean;
  onMore: () => void;
}) {
  const sentinel = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (
      !hasMore ||
      loading ||
      error ||
      !sentinel.current ||
      typeof IntersectionObserver === "undefined"
    )
      return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) onMore();
      },
      { rootMargin: "240px" },
    );
    observer.observe(sentinel.current);
    return () => observer.disconnect();
  }, [hasMore, loading, error, onMore]);
  return (
    <div ref={sentinel} className="list-sentinel">
      {loading && (
        <span role="status" className="list-loader">
          Chargement…
        </span>
      )}
      {error && <p role="alert">{error}</p>}
      {(hasMore || error) && (
        <button
          type="button"
          className="secondary-button"
          disabled={loading}
          onClick={onMore}
        >
          {error ? "Réessayer" : "Afficher la suite"}
        </button>
      )}
    </div>
  );
}
