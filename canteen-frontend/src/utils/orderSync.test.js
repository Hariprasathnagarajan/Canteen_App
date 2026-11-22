import { describe, expect, it, vi } from 'vitest';
import {
  subscribeToOrderUpdates,
  subscribeToMenuUpdates,
  subscribeToTokenUpdates,
  broadcastOrderEvent,
  broadcastMenuEvent,
  broadcastTokenEvent,
} from './orderSync';

describe('orderSync realtime module', () => {
  it('notifies order subscribers on broadcastOrderEvent', () => {
    const handler = vi.fn();
    const unsub = subscribeToOrderUpdates(handler);

    broadcastOrderEvent('order_created', { id: 101, total_tokens: 20 });

    expect(handler).toHaveBeenCalled();
    const payload = handler.mock.calls[0][0];
    expect(payload.type).toBe('order_update');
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
    expect(payload.type).toBe('menu_update');
    expect(payload.action).toBe('menu_item_updated');

    unsub();
  });

  it('notifies token subscribers on broadcastTokenEvent', () => {
    const handler = vi.fn();
    const unsub = subscribeToTokenUpdates(handler);

    broadcastTokenEvent('balance_updated', { user_id: 12, tokens: 40 });

    expect(handler).toHaveBeenCalled();
    const payload = handler.mock.calls[0][0];
    expect(payload.type).toBe('token_update');
    expect(payload.action).toBe('balance_updated');

    unsub();
  });

  it('stops notifying subscribers after unsubscribing', () => {
    const handler = vi.fn();
    const unsub = subscribeToOrderUpdates(handler);

    unsub();
    broadcastOrderEvent('order_accepted', { id: 202 });

    expect(handler).not.toHaveBeenCalled();
  });
});

