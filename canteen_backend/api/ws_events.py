import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.utils import timezone

logger = logging.getLogger(__name__)


def _send_to_group(group_name, event_type, data):
    channel_layer = get_channel_layer()
    if not channel_layer:
        return
    try:
        async_to_sync(channel_layer.group_send)(
            group_name,
            {'type': event_type, 'data': data},
        )
    except Exception:
        logger.exception('Realtime broadcast failed for group %s.', group_name)


def broadcast_order_event(action, order, extra_data=None):
    try:
        user = getattr(order, 'user', None)
        diner = getattr(order, 'diner', None) or getattr(user, 'diner_profile', None)
        payload = {
            'action': action,
            'order_id': order.id,
            'order_number': getattr(order, 'formatted_order_number', None) or f'ORD-{order.id}',
            'status': order.status,
            'total_tokens': getattr(order, 'total_tokens', 0),
            'kitchen_id': getattr(order, 'kitchen_id', None),
            'office_id': getattr(order, 'office_id', None),
            'user_id': getattr(order, 'user_id', None),
            'username': user.username if user else 'Customer',
            'timestamp': timezone.now().isoformat(),
        }
        if extra_data and isinstance(extra_data, dict):
            payload.update(extra_data)
        if diner and (action == 'order_created' or getattr(order, 'tokens_refunded', False)):
            payload['wallet'] = {'monthly_tokens': diner.monthly_tokens}

        _send_to_group('orders_staff', 'order_event', payload)
        if order.user_id:
            _send_to_group(f'user_{order.user_id}', 'order_event', payload)
    except Exception:
        logger.exception('Order realtime broadcast failed for order %s.', getattr(order, 'id', None))


def broadcast_menu_event(action, item, extra_data=None):
    try:
        payload = {
            'action': action,
            'item_id': getattr(item, 'id', None),
            'name': getattr(item, 'name', ''),
            'category': getattr(item, 'category', ''),
            'price': getattr(item, 'price', 0),
            'price_inr': str(getattr(item, 'price_inr', '0.00')),
            'is_available': getattr(item, 'is_available', True),
            'is_deleted': getattr(item, 'is_deleted', False),
            'kitchen_id': getattr(item, 'kitchen_id', None),
            'timestamp': timezone.now().isoformat(),
        }
        if extra_data and isinstance(extra_data, dict):
            payload.update(extra_data)
        _send_to_group('canteen_broadcast', 'menu_event', payload)
    except Exception:
        logger.exception('Menu realtime broadcast failed for item %s.', getattr(item, 'id', None))
