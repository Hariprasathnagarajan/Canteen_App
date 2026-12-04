import { useState, useEffect, useRef, useCallback } from 'react';
import { useMenuAndOrderSocket } from '../utils/orderSync';

const resourceCache = new Map();
const MENU_EVENTS = new Set(['menu_updated', 'menu']);
const ORDER_EVENTS = new Set(['order_updated', 'orders']);

export function useRealtimeResource({
  fetcher,
  eventTypes = [],
  deps = [],
  cacheKey = null,
  enabled = true,
  debounceMs = 150,
}) {
  const resolvedCacheKey = cacheKey || (deps.length ? JSON.stringify(deps) : null);
  const initialData = resolvedCacheKey ? resourceCache.get(resolvedCacheKey) : undefined;
  const hasInitialCache = useRef(initialData !== undefined).current;
  const [data, setData] = useState(initialData ?? null);
  const [loading, setLoading] = useState(!hasInitialCache && enabled);
  const [error, setError] = useState(null);
  const activeAbortRef = useRef(null);
  const debounceTimerRef = useRef(null);
  const isMountedRef = useRef(true);
  const fetcherRef = useRef(fetcher);

  useEffect(() => {
    fetcherRef.current = fetcher;
  }, [fetcher]);

  const executeFetch = useCallback(async (isBackground = false) => {
    if (!enabled) return;
    activeAbortRef.current?.abort();
    const controller = new AbortController();
    activeAbortRef.current = controller;

    if (!isBackground && !hasInitialCache) setLoading(true);
    setError(null);
    try {
      const result = await fetcherRef.current({ signal: controller.signal });
      if (!isMountedRef.current || controller.signal.aborted) return;
      const payload = result?.data ?? result;
      setData(payload);
      if (resolvedCacheKey) resourceCache.set(resolvedCacheKey, payload);
    } catch (requestError) {
      if (!controller.signal.aborted && isMountedRef.current) setError(requestError);
    } finally {
      if (isMountedRef.current && !controller.signal.aborted) setLoading(false);
    }
  }, [enabled, hasInitialCache, resolvedCacheKey]);

  useEffect(() => {
    isMountedRef.current = true;
    executeFetch(hasInitialCache);
    return () => {
      isMountedRef.current = false;
      activeAbortRef.current?.abort();
      if (debounceTimerRef.current) clearTimeout(debounceTimerRef.current);
    };
  }, [executeFetch, hasInitialCache]);

  const normalizedEvents = (Array.isArray(eventTypes) ? eventTypes : [eventTypes])
    .map((eventType) => String(eventType).toLowerCase());
  const listensToMenu = normalizedEvents.some((eventType) => MENU_EVENTS.has(eventType));
  const listensToOrders = normalizedEvents.some((eventType) => ORDER_EVENTS.has(eventType));

  const scheduleRefetch = useCallback(() => {
    if (debounceTimerRef.current) clearTimeout(debounceTimerRef.current);
    debounceTimerRef.current = setTimeout(() => executeFetch(true), debounceMs);
  }, [debounceMs, executeFetch]);

  useMenuAndOrderSocket({
    enabled: enabled && (listensToMenu || listensToOrders),
    onMenuUpdate: listensToMenu ? scheduleRefetch : undefined,
    onOrderUpdate: listensToOrders ? scheduleRefetch : undefined,
  });

  return { data, loading, error, refetch: executeFetch, setData };
}

export default useRealtimeResource;
