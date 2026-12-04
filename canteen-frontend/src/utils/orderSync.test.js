import { describe, expect, it, vi } from 'vitest';
import {
  subscribeToOrderUpdates,
  subscribeToMenuUpdates,
  broadcastOrderEvent,
  broadcastMenuEvent,
  connectWebSocket,
} from './orderSync';

describe('orderSync realtime module', () => {
  it('notifies order subscribers on broadcastOrderEvent', () => {
    const handler = vi.fn();
    const unsub = subscribeToOrderUpdates(handler);

    broadcastOrderEvent('order_created', { id: 101, total_tokens: 20 });

    expect(handler).toHaveBeenCalled();
    const payload = handler.mock.calls[0][0];
    expect(payload.type).toBe('order_updated');
    expect(payload.action).toBe('order_created');
    expect(payload.data.id).toBe(101);

    unsub();
  });

  it('notifies menu subscribers on broadcastMenuEvent', () => {
    const handler = vi.fn();
    const unsub = subscribeToMenuUpdates(handler);

    broadcastMenuEvent('menu_item_updated', { id: 5, name: 'Samosa', is_available: false });

    expect(handler).toHaveBeenCalled();
    const payload = handler.mock.calls[0][0];
    expect(payload.type).toBe('menu_updated');
    expect(payload.action).toBe('menu_item_updated');

    unsub();
  });

  it('stops notifying subscribers after unsubscribing', () => {
    const handler = vi.fn();
    const unsub = subscribeToOrderUpdates(handler);

    unsub();
    broadcastOrderEvent('order_accepted', { id: 202 });

    expect(handler).not.toHaveBeenCalled();
  });

  it('does not open a socket without a mounted menu or order consumer', () => {
    const originalWebSocket = globalThis.WebSocket;
    const socketSpy = vi.fn();
    vi.stubGlobal('WebSocket', socketSpy);

    connectWebSocket();

    expect(socketSpy).not.toHaveBeenCalled();
    vi.stubGlobal('WebSocket', originalWebSocket);
  });
});

