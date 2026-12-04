import logging

from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .models import MenuItem, Order
from .ws_events import broadcast_menu_event, broadcast_order_event

logger = logging.getLogger(__name__)


@receiver(post_save, sender=Order)
def order_post_save_handler(sender, instance, created, update_fields=None, **kwargs):
    if not created and update_fields is not None and 'status' not in update_fields:
        return

    action = 'order_created' if created else f'order_{instance.status}'
    order_id = instance.id

    def dispatch():
        try:
            order = Order.objects.select_related('user', 'diner').get(pk=order_id)
            broadcast_order_event(action, order)
        except Order.DoesNotExist:
            return
        except Exception:
            logger.exception('Order signal dispatch failed for order %s.', order_id)

    transaction.on_commit(dispatch)


@receiver(post_save, sender=MenuItem)
def menu_item_post_save_handler(sender, instance, created, **kwargs):
    action = 'menu_item_created' if created else 'menu_item_updated'
    item_id = instance.id

    def dispatch():
        try:
            item = MenuItem.objects.get(pk=item_id)
            broadcast_menu_event(action, item)
        except MenuItem.DoesNotExist:
            return
        except Exception:
            logger.exception('Menu item signal dispatch failed for item %s.', item_id)

    transaction.on_commit(dispatch)


@receiver(post_delete, sender=MenuItem)
def menu_item_post_delete_handler(sender, instance, **kwargs):
    transaction.on_commit(lambda: broadcast_menu_event('menu_item_deleted', instance))
