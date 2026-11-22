import logging
from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver
from django.db import transaction
from .models import (
    Order,
    MenuItem,
    FinancialTransaction,
    MonthlyAllocationSchedule,
    TokenAllocationPreset,
    GroceryClaimRequest,
    CustomUser,
    CafeteriaDiner,
)
from .ws_events import (
    broadcast_order_event,
    broadcast_menu_event,
    broadcast_token_event,
    broadcast_transaction_event,
    broadcast_batch_event,
    broadcast_claim_event,
    broadcast_user_event,
)

logger = logging.getLogger(__name__)


@receiver(post_save, sender=Order)
def order_post_save_handler(sender, instance, created, **kwargs):
    action = 'order_created' if created else f'order_{instance.status}'
    order_id = instance.id

    def _dispatch():
        try:
            order = Order.objects.select_related('user').get(pk=order_id)
            broadcast_order_event(action, order)
        except Order.DoesNotExist:
            pass
        except Exception as e:
            logger.debug(f"Order signal dispatch error: {e}")

    transaction.on_commit(_dispatch)


@receiver(post_save, sender=MenuItem)
def menu_item_post_save_handler(sender, instance, created, **kwargs):
    action = 'menu_item_created' if created else 'menu_item_updated'
    item_id = instance.id

    def _dispatch():
        try:
            item = MenuItem.objects.get(pk=item_id)
            broadcast_menu_event(action, item)
        except MenuItem.DoesNotExist:
            pass
        except Exception as e:
            logger.debug(f"Menu item signal dispatch error: {e}")

    transaction.on_commit(_dispatch)


@receiver(post_delete, sender=MenuItem)
def menu_item_post_delete_handler(sender, instance, **kwargs):
    broadcast_menu_event('menu_item_deleted', instance)


@receiver(post_save, sender=FinancialTransaction)
def financial_transaction_post_save_handler(sender, instance, created, **kwargs):
    if not created:
        return
    tx_id = instance.id

    def _dispatch():
        try:
            tx = FinancialTransaction.objects.select_related('user', 'diner').get(pk=tx_id)
            broadcast_transaction_event(tx, action='transaction_created')
            if tx.diner_id and tx.user_id:
                tokens = tx.diner.monthly_tokens
                broadcast_token_event(tx.user_id, balance=tokens, transaction=tx, action='balance_updated')
        except FinancialTransaction.DoesNotExist:
            pass
        except Exception as e:
            logger.debug(f"Financial transaction signal dispatch error: {e}")

    transaction.on_commit(_dispatch)


@receiver(post_save, sender=MonthlyAllocationSchedule)
def monthly_batch_post_save_handler(sender, instance, created, **kwargs):
    action = 'batch_created' if created else f'batch_{instance.status}'
    batch_id = instance.id

    def _dispatch():
        try:
            batch = MonthlyAllocationSchedule.objects.get(pk=batch_id)
            broadcast_batch_event(action, batch)
        except MonthlyAllocationSchedule.DoesNotExist:
            pass
        except Exception as e:
            logger.debug(f"Batch signal dispatch error: {e}")

    transaction.on_commit(_dispatch)


@receiver(post_save, sender=TokenAllocationPreset)
def preset_post_save_handler(sender, instance, created, **kwargs):
    action = 'rule_created' if created else 'rule_updated'
    preset_id = instance.id

    def _dispatch():
        try:
            preset = TokenAllocationPreset.objects.get(pk=preset_id)
            broadcast_batch_event(action, preset, extra_data={'rule_id': preset.id, 'tokens': preset.tokens_to_allocate})
        except TokenAllocationPreset.DoesNotExist:
            pass
        except Exception as e:
            logger.debug(f"Preset signal dispatch error: {e}")

    transaction.on_commit(_dispatch)


@receiver(post_delete, sender=TokenAllocationPreset)
def preset_post_delete_handler(sender, instance, **kwargs):
    broadcast_batch_event('rule_deleted', instance, extra_data={'rule_id': instance.id})


@receiver(post_save, sender=GroceryClaimRequest)
def grocery_claim_post_save_handler(sender, instance, created, **kwargs):
    action = 'claim_created' if created else f'claim_{instance.status}'
    claim_id = instance.id

    def _dispatch():
        try:
            claim = GroceryClaimRequest.objects.get(pk=claim_id)
            broadcast_claim_event(action, claim)
        except GroceryClaimRequest.DoesNotExist:
            pass
        except Exception as e:
            logger.debug(f"Claim signal dispatch error: {e}")

    transaction.on_commit(_dispatch)


@receiver(post_save, sender=CustomUser)
def custom_user_post_save_handler(sender, instance, created, **kwargs):
    action = 'user_created' if created else 'user_updated'
    user_id = instance.id

    def _dispatch():
        try:
            user = CustomUser.objects.get(pk=user_id)
            broadcast_user_event(action, user)
        except CustomUser.DoesNotExist:
            pass
        except Exception as e:
            logger.debug(f"User signal dispatch error: {e}")

    transaction.on_commit(_dispatch)


@receiver(post_save, sender=CafeteriaDiner)
def cafeteria_diner_post_save_handler(sender, instance, created, **kwargs):
    action = 'diner_created' if created else 'diner_updated'
    diner_id = instance.id

    def _dispatch():
        try:
            diner = CafeteriaDiner.objects.get(pk=diner_id)
            broadcast_user_event(action, diner)
        except CafeteriaDiner.DoesNotExist:
            pass
        except Exception as e:
            logger.debug(f"Diner signal dispatch error: {e}")

    transaction.on_commit(_dispatch)
