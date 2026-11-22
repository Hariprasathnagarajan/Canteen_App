import logging
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.utils import timezone

logger = logging.getLogger(__name__)


def _send_to_group(group_name, event_type, data):
    """Safely dispatches an event to a Channels group."""
    channel_layer = get_channel_layer()
    if not channel_layer:
        return
    try:
        async_to_sync(channel_layer.group_send)(
            group_name,
            {
                'type': event_type,
                'data': data
            }
        )
    except Exception as e:
        logger.debug(f"WS broadcast error to {group_name}: {e}")


def broadcast_order_event(action, order, extra_data=None):
    """
    Broadcasts order lifecycle events (created, accepted, declined, cancelled, completed)
    to staff monitors ('orders_staff') and directly to the customer ('user_{user_id}').
    """
    try:
        order_number = getattr(order, 'formatted_order_number', None) or f"ORD-{order.id}"
        username = order.user.username if getattr(order, 'user', None) else 'Customer'
        payload = {
            'action': action,
            'order_id': order.id,
            'order_number': order_number,
            'status': order.status,
            'total_tokens': getattr(order, 'total_tokens', 0),
            'kitchen_id': getattr(order, 'kitchen_id', None),
            'office_id': getattr(order, 'office_id', None),
            'user_id': getattr(order, 'user_id', None),
            'username': username,
            'timestamp': timezone.now().isoformat(),
        }
        if extra_data and isinstance(extra_data, dict):
            payload.update(extra_data)

        # Notify kitchen staff
        _send_to_group('orders_staff', 'order_event', payload)

        # Notify the order owner
        if order.user_id:
            _send_to_group(f"user_{order.user_id}", 'order_event', payload)
    except Exception as e:
        logger.error(f"Error in broadcast_order_event: {e}")


def broadcast_menu_event(action, item, extra_data=None):
    """
    Broadcasts menu changes (item added, price updated, toggled in/out of stock, deleted)
    to all active clients via 'canteen_broadcast'.
    """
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
    except Exception as e:
        logger.error(f"Error in broadcast_menu_event: {e}")


def broadcast_token_event(user_id, balance=None, transaction=None, action='balance_updated'):
    """
    Broadcasts token balance updates directly to the affected user ('user_{user_id}').
    """
    try:
        payload = {
            'action': action,
            'user_id': user_id,
            'tokens': balance,
            'monthly_tokens': balance,
            'timestamp': timezone.now().isoformat(),
        }
        if transaction:
            payload['transaction'] = {
                'id': getattr(transaction, 'id', None),
                'type': getattr(transaction, 'transaction_type', ''),
                'amount_tokens': getattr(transaction, 'amount_tokens', 0),
                'notes': getattr(transaction, 'notes', ''),
            }

        _send_to_group(f"user_{user_id}", 'token_event', payload)
    except Exception as e:
        logger.error(f"Error in broadcast_token_event: {e}")


def broadcast_transaction_event(transaction, action='transaction_created'):
    """
    Broadcasts financial transaction creation to admin and finance monitors ('transactions_admin').
    """
    try:
        username = transaction.user.username if getattr(transaction, 'user', None) else 'Company'
        payload = {
            'action': action,
            'transaction_id': transaction.id,
            'user_id': transaction.user_id,
            'username': username,
            'transaction_type': transaction.transaction_type,
            'amount_tokens': transaction.amount_tokens,
            'payment_reference': transaction.payment_reference,
            'notes': transaction.notes,
            'created_at': transaction.created_at.isoformat() if hasattr(transaction, 'created_at') else timezone.now().isoformat(),
        }
        _send_to_group('transactions_admin', 'transaction_event', payload)
    except Exception as e:
        logger.error(f"Error in broadcast_transaction_event: {e}")


def broadcast_batch_event(action, batch, extra_data=None):
    """
    Broadcasts token batch events (created, scheduled, executed, updated)
    to 'global_super_admin' and 'office_{office_id}'.
    """
    try:
        office_id = getattr(batch, 'office_id', None)
        payload = {
            'action': action,
            'batch_id': getattr(batch, 'id', None),
            'batch_name': getattr(batch, 'batch_name', ''),
            'status': getattr(batch, 'status', ''),
            'office_id': office_id,
            'total_users_impacted': getattr(batch, 'total_users_impacted', 0),
            'total_tokens_allocated': getattr(batch, 'total_tokens_allocated', 0),
            'timestamp': timezone.now().isoformat(),
        }
        if extra_data and isinstance(extra_data, dict):
            payload.update(extra_data)

        _send_to_group('global_super_admin', 'batch_event', payload)
        if office_id:
            _send_to_group(f"office_{office_id}", 'batch_event', payload)
        _send_to_group('transactions_admin', 'batch_event', payload)
    except Exception as e:
        logger.error(f"Error in broadcast_batch_event: {e}")


def broadcast_claim_event(action, claim, extra_data=None):
    """
    Broadcasts grocery claim status changes (submitted, approved, rejected, paid)
    to finance monitors ('transactions_admin'), submitter ('user_{submitted_by_id}'),
    and 'global_super_admin'.
    """
    try:
        office_id = getattr(claim, 'office_id', None)
        payload = {
            'action': action,
            'claim_id': getattr(claim, 'id', None),
            'status': getattr(claim, 'status', ''),
            'amount': float(getattr(claim, 'amount', 0) or getattr(claim, 'requested_amount_inr', 0) or 0),
            'submitted_by_id': getattr(claim, 'submitted_by_id', None),
            'office_id': office_id,
            'timestamp': timezone.now().isoformat(),
        }
        if extra_data and isinstance(extra_data, dict):
            payload.update(extra_data)

        _send_to_group('global_super_admin', 'claim_event', payload)
        _send_to_group('transactions_admin', 'claim_event', payload)
        if office_id:
            _send_to_group(f"office_{office_id}", 'claim_event', payload)
        if claim.submitted_by_id:
            _send_to_group(f"user_{claim.submitted_by_id}", 'claim_event', payload)
    except Exception as e:
        logger.error(f"Error in broadcast_claim_event: {e}")


def broadcast_user_event(action, user_or_diner, extra_data=None):
    """
    Broadcasts user / diner profile changes (created, updated, deleted, role changed)
    to 'global_super_admin', 'office_{office_id}', and 'user_{user_id}'.
    """
    try:
        user_id = getattr(user_or_diner, 'id', None) if not hasattr(user_or_diner, 'auth_user_id') else getattr(user_or_diner, 'auth_user_id')
        office_id = getattr(user_or_diner, 'office_id', None)
        payload = {
            'action': action,
            'user_id': user_id,
            'office_id': office_id,
            'role': getattr(user_or_diner, 'role', '') or getattr(user_or_diner, 'diner_type', ''),
            'timestamp': timezone.now().isoformat(),
        }
        if extra_data and isinstance(extra_data, dict):
            payload.update(extra_data)

        _send_to_group('global_super_admin', 'user_event', payload)
        if office_id:
            _send_to_group(f"office_{office_id}", 'user_event', payload)
        if user_id:
            _send_to_group(f"user_{user_id}", 'user_event', payload)
    except Exception as e:
        logger.error(f"Error in broadcast_user_event: {e}")


