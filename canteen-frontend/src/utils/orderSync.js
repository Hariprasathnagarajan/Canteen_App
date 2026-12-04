import { useEffect, useRef } from 'react';
import { useLocation } from 'react-router-dom';
import { getAccessToken } from './api';
import { resolveWsUrl } from './apiConfig';

const CHANNEL_NAME = 'vcafe_realtime_channel';
const PUBLIC_PATHS = new Set(['/login', '/forgot-password', '/reset-password']);
const normalizePath = (pathname) => pathname.replace(/\/+$/, '') || '/';

const orderListeners = new Set();
const menuListeners = new Set();

let broadcastChannel = null;
let nativeSocket = null;
let activeConsumers = 0;
let pingInterval = null;
let reconnectTimer = null;
let reconnectAttempts = 0;

try {
  if (typeof window !== 'undefined' && 'BroadcastChannel' in window) {
    broadcastChannel = new BroadcastChannel(CHANNEL_NAME);
    broadcastChannel.onmessage = ({ data }) => dispatchPayload(data, false);
  }
} catch (error) {
  console.warn('Cross-tab realtime updates are unavailable.', error);
}

if (typeof import.meta !== 'undefined' && import.meta.hot) {
  import.meta.hot.on('canteen:order_transaction', (data) => {
    dispatchPayload({ type: 'order_updated', ...(data || {}) }, false);
  });
  import.meta.hot.on('canteen:menu_update', (data) => {
    dispatchPayload({ type: 'menu_updated', ...(data || {}) }, false);
  });
}

function isPublicPath(pathname = window.location.pathname) {
  return PUBLIC_PATHS.has(normalizePath(pathname));
}

function getWsEndpoint() {
  if (typeof window === 'undefined') return '';
  const configuredWs = import.meta?.env?.VITE_WS_URL || '';
  const configuredApi = import.meta?.env?.VITE_API_URL || '';
  let endpoint = resolveWsUrl({
    hostname: window.location.hostname,
    configuredUrl: configuredWs,
    apiUrl: configuredApi,
  });
  const token = getAccessToken();
  if (endpoint && token) {
    const separator = endpoint.includes('?') ? '&' : '?';
    endpoint = `${endpoint}${separator}token=${encodeURIComponent(token)}`;
  }
  return endpoint;
}

function clearSocketTimers() {
  if (pingInterval) {
    clearInterval(pingInterval);
    pingInterval = null;
  }
  if (reconnectTimer) {
    clearTimeout(reconnectTimer);
    reconnectTimer = null;
  }
}

export const disconnectWebSocket = () => {
  clearSocketTimers();
  const socket = nativeSocket;
  nativeSocket = null;
  if (socket && typeof WebSocket !== 'undefined' && socket.readyState < WebSocket.CLOSING) {
    socket.close();
  }
};

function canConnect() {
  return typeof window !== 'undefined'
    && typeof WebSocket !== 'undefined'
    && activeConsumers > 0
    && !isPublicPath()
    && Boolean(getAccessToken());
}

export const connectWebSocket = () => {
  if (!canConnect()) return;
  if (nativeSocket && (nativeSocket.readyState === WebSocket.OPEN || nativeSocket.readyState === WebSocket.CONNECTING)) {
    return;
  }
  const wsUrl = getWsEndpoint();
  if (!wsUrl) return;

  try {
    const socket = new WebSocket(wsUrl);
    nativeSocket = socket;

    socket.onopen = () => {
      reconnectAttempts = 0;
      if (reconnectTimer) {
        clearTimeout(reconnectTimer);
        reconnectTimer = null;
      }
      if (pingInterval) clearInterval(pingInterval);
      pingInterval = setInterval(() => {
        if (nativeSocket === socket && socket.readyState === WebSocket.OPEN) {
          socket.send(JSON.stringify({ type: 'ping', timestamp: Date.now() }));
        }
      }, 25000);
    };

    socket.onmessage = (event) => {
      try {
        const payload = JSON.parse(event.data);
        if (payload?.type !== 'pong') dispatchPayload(payload);
      } catch (error) {
        console.warn('Ignoring an invalid realtime message.', error);
      }
    };

    socket.onclose = () => {
      if (nativeSocket !== socket) return;
      nativeSocket = null;
      if (pingInterval) {
        clearInterval(pingInterval);
        pingInterval = null;
      }
      scheduleReconnect();
    };

    socket.onerror = () => socket.close();
  } catch (error) {
    console.error('Could not open the realtime connection.', error);
    scheduleReconnect();
  }
};

function scheduleReconnect() {
  if (reconnectTimer || !canConnect()) return;
  const delay = Math.min(15000, 1500 * Math.pow(1.5, reconnectAttempts));
  reconnectAttempts += 1;
  reconnectTimer = setTimeout(() => {
    reconnectTimer = null;
    connectWebSocket();
  }, delay);
}

function acquireSocket() {
  if (!getAccessToken() || typeof window === 'undefined' || isPublicPath()) return () => {};
  activeConsumers += 1;
  connectWebSocket();
  return () => {
    activeConsumers = Math.max(0, activeConsumers - 1);
    if (activeConsumers === 0) {
      reconnectAttempts = 0;
      disconnectWebSocket();
    }
  };
}

function dispatchPayload(payload, syncToSiblings = true) {
  if (!payload) return;
  const type = payload.type || '';
  const isOrderEvent = type === 'order_updated' || type === 'order_update';
  const isMenuEvent = type === 'menu_updated' || type === 'menu_update';

  if (!isOrderEvent && !isMenuEvent) return;

  const event = {
    ...payload,
    type: isOrderEvent ? 'order_updated' : 'menu_updated',
  };
  const listeners = isOrderEvent ? orderListeners : menuListeners;
  listeners.forEach((callback) => {
    try {
      callback(event);
    } catch (error) {
      console.error('Realtime event listener failed.', error);
    }
  });

  if (syncToSiblings && broadcastChannel) {
    broadcastChannel.postMessage(event);
  }
}

export const subscribeToOrderUpdates = (callback) => {
  orderListeners.add(callback);
  return () => orderListeners.delete(callback);
};

export const subscribeToMenuUpdates = (callback) => {
  menuListeners.add(callback);
  return () => menuListeners.delete(callback);
};

export function useMenuAndOrderSocket({ enabled = true, onMenuUpdate, onOrderUpdate } = {}) {
  const location = useLocation();
  const callbacksRef = useRef({ onMenuUpdate, onOrderUpdate });
  callbacksRef.current = { onMenuUpdate, onOrderUpdate };

  useEffect(() => {
    if (!enabled || PUBLIC_PATHS.has(normalizePath(location.pathname))) return undefined;

    const unsubscribeMenu = subscribeToMenuUpdates((event) => callbacksRef.current.onMenuUpdate?.(event));
    const unsubscribeOrder = subscribeToOrderUpdates((event) => callbacksRef.current.onOrderUpdate?.(event));
    const releaseSocket = acquireSocket();
    return () => {
      unsubscribeMenu();
      unsubscribeOrder();
      releaseSocket();
    };
  }, [enabled, location.pathname]);
}

export const broadcastOrderEvent = (action, data = {}) => {
  dispatchPayload({
    type: 'order_updated',
    action,
    data,
    order_id: data.id || data.order_id || data.orderId,
    timestamp: Date.now(),
  });
};

export const broadcastMenuEvent = (action, data = {}) => {
  dispatchPayload({
    type: 'menu_updated',
    action,
    data,
    timestamp: Date.now(),
  });
};

if (typeof window !== 'undefined') {
  window.addEventListener('auth:unauthorized', disconnectWebSocket);
}
