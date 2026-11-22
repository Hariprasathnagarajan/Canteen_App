import { useState, useEffect, useRef, useCallback } from 'react';
import { subscribeToRealtimeEvents } from '../utils/orderSync';

// In-memory stale-while-revalidate cache
const resourceCache = new Map();

/**
 * Custom React hook for real-time resource synchronization.
 *
 * @param {Object} options
 * @param {Function} options.fetcher - Async function returning data
 * @param {Array<string>|string} options.eventTypes - Real-time event types to listen for
 * @param {Array} [options.deps=[]] - Dependency array to trigger refetch
 * @param {string} [options.cacheKey] - Optional explicit cache key
 * @param {boolean} [options.enabled=true] - Whether fetching is active
 * @param {number} [options.debounceMs=150] - Debounce interval for rapid WS bursts
 *
 * @returns {{ data: any, loading: boolean, error: any, refetch: Function, setData: Function }}
 */
export function useRealtimeResource({
  fetcher,
  eventTypes = [],
  deps = [],
  cacheKey = null,
  enabled = true,
  debounceMs = 150,
}) {
  const resolvedCacheKey = cacheKey || (deps.length ? JSON.stringify(deps) : null);
  const cachedData = resolvedCacheKey && resourceCache.has(resolvedCacheKey)
    ? resourceCache.get(resolvedCacheKey)
    : null;

  const [data, setData] = useState(cachedData);
  const [loading, setLoading] = useState(!cachedData && enabled);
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

    // Abort pending in-flight request
    if (activeAbortRef.current) {
      activeAbortRef.current.abort();
    }
    const controller = new AbortController();
    activeAbortRef.current = controller;

    if (!isBackground && !cachedData) {
      setLoading(true);
    }
    setError(null);

    try {
      const result = await fetcherRef.current({ signal: controller.signal });
      if (!isMountedRef.current || controller.signal.aborted) return;

      const payload = result?.data ?? result;
      setData(payload);
      if (resolvedCacheKey) {
        resourceCache.set(resolvedCacheKey, payload);
      }
      setError(null);
    } catch (err) {
      if (controller.signal.aborted) return;
      if (isMountedRef.current) {
        setError(err);
      }
    } finally {
      if (isMountedRef.current && !controller.signal.aborted) {
        setLoading(false);
      }
    }
  }, [enabled, resolvedCacheKey, cachedData]);

  // Initial fetch and on deps change
  useEffect(() => {
    isMountedRef.current = true;
    executeFetch(Boolean(cachedData));

    return () => {
      isMountedRef.current = false;
      if (activeAbortRef.current) {
        activeAbortRef.current.abort();
      }
      if (debounceTimerRef.current) {
        clearTimeout(debounceTimerRef.current);
      }
    };
  }, deps); // eslint-disable-line react-hooks/exhaustive-deps

  // Real-time WebSocket event subscription
  useEffect(() => {
    if (!enabled || !eventTypes || (Array.isArray(eventTypes) && !eventTypes.length)) return undefined;

    const handleRealtimeEvent = () => {
      if (debounceTimerRef.current) {
        clearTimeout(debounceTimerRef.current);
      }
      debounceTimerRef.current = setTimeout(() => {
        executeFetch(true);
      }, debounceMs);
    };

    const unsubscribe = subscribeToRealtimeEvents(eventTypes, handleRealtimeEvent);
    return () => {
      unsubscribe();
      if (debounceTimerRef.current) {
        clearTimeout(debounceTimerRef.current);
      }
    };
  }, [enabled, JSON.stringify(eventTypes), executeFetch, debounceMs]); // eslint-disable-line react-hooks/exhaustive-deps

  return {
    data,
    loading,
    error,
    refetch: executeFetch,
    setData,
  };
}

export default useRealtimeResource;
