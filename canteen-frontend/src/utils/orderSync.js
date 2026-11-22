/**
 * Real-time Canteen Synchronization Module
 *
 * Provides sub-second real-time synchronization of Orders, Menus, and Tokens/Transactions across:
 * 1. Native WebSockets (Django Channels ASGI backend / Render / Proxy)
 * 2. BroadcastChannel ('vcafe_realtime_channel') for 0ms cross-tab instant reactivity
 * 3. Vite HMR WebSocket custom events during local development
 */

import { resolveWsUrl } from './apiConfig';

const CHANNEL_NAME = 'vcafe_realtime_channel';

// Subscriber registries
const orderListeners = new Set();
const menuListeners = new Set();
const tokenListeners = new Set();
const transactionListeners = new Set();
const batchListeners = new Set();
const claimListeners = new Set();
const userListeners = new Set();
const globalListeners = new Set();

let currentUser = null;
let broadcastChannel = null;
let nativeSocket = null;
let pingInterval = null;
let reconnectTimer = null;
let reconnectAttempts = 0;

// Initialize cross-tab BroadcastChannel
try {
  if (typeof window !== 'undefined' && 'BroadcastChannel' in window) {
    broadcastChannel = new BroadcastChannel(CHANNEL_NAME);
    broadcastChannel.onmessage = (event) => {
      if (event?.data) {
        dispatchPayload(event.data, false);
      }
    };
  }
} catch (e) {
  // Graceful fallback if BroadcastChannel is blocked
}

// Listen to Vite Dev Server WebSocket custom events
if (typeof import.meta !== 'undefined' && import.meta.hot) {
  import.meta.hot.on('canteen:order_transaction', (data) => {
    dispatchPayload({ type: 'order_update', ...(data || {}) }, false);
  });
  import.meta.hot.on('canteen:menu_update', (data) => {
    dispatchPayload({ type: 'menu_update', ...(data || {}) }, false);
  });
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
  try {
    const token = localStorage.getItem('vcafe_access_token') || localStorage.getItem('access_token');
    if (token) {
      const sep = endpoint.includes('?') ? '&' : '?';
      endpoint = `${endpoint}${sep}token=${encodeURIComponent(token)}`;
    }
  } catch (e) {}
  return endpoint;
}

/**
 * Initializes the native WebSocket connection with auto-reconnect and heartbeat.
 */
export const initNativeSocket = () => {
  if (typeof window === 'undefined' || typeof WebSocket === 'undefined') return;

  const wsUrl = getWsEndpoint();
  if (!wsUrl) return;

  if (nativeSocket && (nativeSocket.readyState === WebSocket.OPEN || nativeSocket.readyState === WebSocket.CONNECTING)) {
    return;
  }

  try {
    nativeSocket = new WebSocket(wsUrl);

    nativeSocket.onopen = () => {
      reconnectAttempts = 0;
      if (reconnectTimer) {
        clearTimeout(reconnectTimer);
        reconnectTimer = null;
      }

      // Start ping heartbeat every 25 seconds to keep connection alive on proxies & Render
      if (pingInterval) clearInterval(pingInterval);
      pingInterval = setInterval(() => {
        if (nativeSocket && nativeSocket.readyState === WebSocket.OPEN) {
          try {
            nativeSocket.send(JSON.stringify({ type: 'ping', timestamp: Date.now() }));
          } catch (e) {}
        }
      }, 25000);

      // Resubscribe active user if available
      if (currentUser) {
        sendSubscription(currentUser);
      }
    };

    nativeSocket.onmessage = (event) => {
      try {
        const payload = JSON.parse(event.data);
        if (payload?.type === 'pong') return;
        dispatchPayload(payload, false);
      } catch (err) {
        // Ignored unparsable frames
      }
    };

    nativeSocket.onclose = () => {
      if (pingInterval) {
        clearInterval(pingInterval);
        pingInterval = null;
      }
      scheduleReconnect();
    };

    nativeSocket.onerror = () => {
      try {
        nativeSocket.close();
      } catch (e) {}
    };
  } catch (err) {
    scheduleReconnect();
  }
};

function scheduleReconnect() {
  if (reconnectTimer) return;
  // Exponential backoff: 1.5s -> 3s -> 6s -> 12s, capped at 15s
  const delay = Math.min(15000, 1500 * Math.pow(1.5, reconnectAttempts));
  reconnectAttempts += 1;
  reconnectTimer = setTimeout(() => {
    reconnectTimer = null;
    initNativeSocket();
  }, delay);
}

function sendSubscription(user) {
  if (!nativeSocket || nativeSocket.readyState !== WebSocket.OPEN) return;
  try {
    nativeSocket.send(JSON.stringify({
      type: 'subscribe',
      user_id: user?.id,
      office_id: user?.office_id || user?.diner_profile?.office_id,
      role: user?.role,
      is_staff: Boolean(user?.role && ['staff', 'staff_admin', 'admin', 'super_admin'].includes(user.role)),
    }));
  } catch (e) {}
}

/**
 * Register current logged-in user so the WebSocket joins user-specific and role-specific channels.
 */
export const registerWsUser = (user) => {
  const prevId = currentUser?.id;
  currentUser = user;
  if (user && (!prevId || prevId !== user.id)) {
    if (nativeSocket && nativeSocket.readyState === WebSocket.OPEN) {
      try {
        nativeSocket.close();
      } catch (e) {}
      initNativeSocket();
      return;
    }
  }
  sendSubscription(user);
};

/**
 * Internal router to notify relevant subscriber sets.
 */
function dispatchPayload(payload, syncToSiblings = true) {
  if (!payload) return;

  const type = payload.type || '';
  const action = payload.action || '';

  // 1. Order updates
  if (type === 'order_update' || action.startsWith('order_') || action === 'status_changed') {
    orderListeners.forEach((cb) => {
      try { cb(payload); } catch (e) { console.error('Error in order listener:', e); }
    });
  }

  // 2. Menu updates
  if (type === 'menu_update' || action.startsWith('menu_item_')) {
    menuListeners.forEach((cb) => {
      try { cb(payload); } catch (e) { console.error('Error in menu listener:', e); }
    });
  }

  // 3. Token balance updates
  if (
    type === 'token_update' ||
    type === 'wallet_updated' ||
    action === 'balance_updated' ||
    action.startsWith('token_') ||
    action === 'wallet_updated'
  ) {
    tokenListeners.forEach((cb) => {
      try { cb(payload); } catch (e) { console.error('Error in token listener:', e); }
    });
  }

  // 4. Financial transaction updates
  if (type === 'transaction_update' || action.startsWith('transaction_')) {
    transactionListeners.forEach((cb) => {
      try { cb(payload); } catch (e) { console.error('Error in transaction listener:', e); }
    });
  }

  // 5. Batch updates
  if (type === 'batch_updated' || action.startsWith('batch_') || action.startsWith('rule_')) {
    batchListeners.forEach((cb) => {
      try { cb(payload); } catch (e) { console.error('Error in batch listener:', e); }
    });
  }

  // 6. Claim updates
  if (type === 'claim_updated' || action.startsWith('claim_')) {
    claimListeners.forEach((cb) => {
      try { cb(payload); } catch (e) { console.error('Error in claim listener:', e); }
    });
  }

  // 7. User updates
  if (type === 'user_updated' || action.startsWith('user_') || action.startsWith('diner_')) {
    userListeners.forEach((cb) => {
      try { cb(payload); } catch (e) { console.error('Error in user listener:', e); }
    });
  }

  // 8. Global subscribers
  globalListeners.forEach((cb) => {
    try { cb(payload); } catch (e) { console.error('Error in global listener:', e); }
  });

  // 9. Broadcast across sibling tabs if originated locally
  if (syncToSiblings && broadcastChannel) {
    try {
      broadcastChannel.postMessage(payload);
    } catch (e) {}
  }
}

// ----------------- Subscription Functions -----------------

export const subscribeToOrderUpdates = (callback) => {
  orderListeners.add(callback);
  return () => orderListeners.delete(callback);
};

export const subscribeToMenuUpdates = (callback) => {
  menuListeners.add(callback);
  return () => menuListeners.delete(callback);
};

export const subscribeToTokenUpdates = (callback) => {
  tokenListeners.add(callback);
  return () => tokenListeners.delete(callback);
};

export const subscribeToTransactionUpdates = (callback) => {
  transactionListeners.add(callback);
  return () => transactionListeners.delete(callback);
};

export const subscribeToBatchUpdates = (callback) => {
  batchListeners.add(callback);
  return () => batchListeners.delete(callback);
};

export const subscribeToClaimUpdates = (callback) => {
  claimListeners.add(callback);
  return () => claimListeners.delete(callback);
};

export const subscribeToUserUpdates = (callback) => {
  userListeners.add(callback);
  return () => userListeners.delete(callback);
};

export const subscribeToAllUpdates = (callback) => {
  globalListeners.add(callback);
  return () => globalListeners.delete(callback);
};

/**
 * Universal multi-event subscriber helper.
 * Accepts one or an array of event types (e.g. ['order_updated', 'menu_updated'])
 * and registers listener for all of them. Returns single cleanup function.
 */
export const subscribeToRealtimeEvents = (eventTypes, callback) => {
  const unsubscribers = [];
  const normalized = Array.isArray(eventTypes) ? eventTypes : [eventTypes];

  for (const et of normalized) {
    if (et === 'order_updated' || et === 'orders') {
      unsubscribers.push(subscribeToOrderUpdates(callback));
    } else if (et === 'menu_updated' || et === 'menu') {
      unsubscribers.push(subscribeToMenuUpdates(callback));
    } else if (et === 'wallet_updated' || et === 'token_update' || et === 'tokens') {
      unsubscribers.push(subscribeToTokenUpdates(callback));
    } else if (et === 'transaction_updated' || et === 'transactions') {
      unsubscribers.push(subscribeToTransactionUpdates(callback));
    } else if (et === 'batch_updated' || et === 'batches') {
      unsubscribers.push(subscribeToBatchUpdates(callback));
    } else if (et === 'claim_updated' || et === 'claims') {
      unsubscribers.push(subscribeToClaimUpdates(callback));
    } else if (et === 'user_updated' || et === 'users') {
      unsubscribers.push(subscribeToUserUpdates(callback));
    } else {
      unsubscribers.push(subscribeToAllUpdates(callback));
    }
  }

  return () => {
    unsubscribers.forEach((unsub) => {
      try { unsub(); } catch (e) {}
    });
  };
};

// ----------------- Broadcast Helpers -----------------

export const broadcastOrderEvent = (action, data = {}) => {
  const payload = {
    type: 'order_update',
    action,
    data,
    orderId: data.id || data.orderId,
    timestamp: Date.now(),
  };

  dispatchPayload(payload, true);

  // Send via WebSocket to server
  if (nativeSocket && nativeSocket.readyState === WebSocket.OPEN) {
    try {
      nativeSocket.send(JSON.stringify({
        type: 'broadcast_order',
        action,
        data,
      }));
    } catch (e) {}
  }

  // Vite Dev Server custom event
  if (typeof import.meta !== 'undefined' && import.meta.hot) {
    try {
      import.meta.hot.send('canteen:order_transaction', payload);
    } catch (e) {}
  }
};

export const broadcastMenuEvent = (action, data = {}) => {
  const payload = {
    type: 'menu_update',
    action,
    data,
    timestamp: Date.now(),
  };

  dispatchPayload(payload, true);

  if (typeof import.meta !== 'undefined' && import.meta.hot) {
    try {
      import.meta.hot.send('canteen:menu_update', payload);
    } catch (e) {}
  }
};

export const broadcastTokenEvent = (action, data = {}) => {
  const payload = {
    type: 'token_update',
    action,
    data,
    timestamp: Date.now(),
  };

  dispatchPayload(payload, true);
};

// Start native socket on module load in browser
initNativeSocket();
