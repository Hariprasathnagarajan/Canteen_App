import json
import logging
from urllib.parse import parse_qs
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from channels.db import database_sync_to_async
from rest_framework_simplejwt.tokens import AccessToken

logger = logging.getLogger(__name__)


@database_sync_to_async
def get_user_from_token(token_str):
    if not token_str:
        return None
    try:
        token = AccessToken(token_str)
        user_id = token.get('user_id') or token.get('id')
        if user_id:
            from api.models import CustomUser
            return CustomUser.objects.filter(id=user_id, is_active=True, is_deleted=False).select_related('office', 'diner_profile').first()
    except Exception as e:
        logger.debug(f"JWT WS auth failed: {e}")
    return None


@database_sync_to_async
def get_user_office_id(user):
    office_id = getattr(user, "office_id", None)
    if office_id:
        return office_id
    from api.models import CafeteriaDiner
    return CafeteriaDiner.objects.filter(auth_user_id=user.id).values_list("office_id", flat=True).first()


class CanteenConsumer(AsyncJsonWebsocketConsumer):
    """
    Unified WebSocket consumer for the Canteen App.
    Handles real-time events for:
      - Orders (created, accepted, declined, cancelled, completed)
      - Menu items (added, updated, toggled in/out of stock, deleted)
      - Token balances & Financial transactions
      - Batch allocations & Quota updates
      - Grocery Claims & Financial reconciliations
      - User & Diner profile updates
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.groups_joined = set()

    async def connect(self):
        # 1. Always join global broadcast group (for menu updates & global announcements)
        await self._join_group("canteen_broadcast")

        # Check for JWT token in query string if not authenticated via session/scope
        user = self.scope.get("user")
        if not user or not user.is_authenticated:
            query_string = self.scope.get("query_string", b"").decode("utf-8")
            params = parse_qs(query_string)
            token_list = params.get("token") or params.get("access_token")
            if token_list:
                token_user = await get_user_from_token(token_list[0])
                if token_user:
                    user = token_user
                    self.scope["user"] = user
            else:
                headers = dict(self.scope.get("headers", []))
                cookie_header = headers.get(b"cookie", b"").decode("utf-8")
                if cookie_header:
                    from http.cookies import SimpleCookie
                    cookie = SimpleCookie()
                    try:
                        cookie.load(cookie_header)
                        for key in ["access_token", "access", "jwt", "vcafe_access_token"]:
                            if key in cookie:
                                token_user = await get_user_from_token(cookie[key].value)
                                if token_user:
                                    user = token_user
                                    self.scope["user"] = user
                                    break
                    except Exception:
                        pass

        if user and user.is_authenticated:
            # 2. Join personal user group for direct notifications (order updates, token balance changes)
            await self._join_group(f"user_{user.id}")

            # 3. Staff, staff admin, and admins join staff orders & transactions monitoring groups
            role = getattr(user, "role", "")
            if role in ["staff", "staff_admin", "admin", "super_admin"]:
                await self._join_group("orders_staff")
                await self._join_group("transactions_admin")

            # 4. Office-specific group (check both user.office_id and diner_profile.office_id)
            user_office_id = await get_user_office_id(user)
            if user_office_id:
                await self._join_group(f"office_{user_office_id}")

            # 5. Global Super Admin group for global real-time visibility across all offices
            if role == "super_admin" or getattr(user, "is_superuser", False):
                await self._join_group("global_super_admin")

        await self.accept()

        await self.send_json({
            "type": "connected",
            "message": "Connected to Canteen Realtime Service",
            "user_id": getattr(user, "id", None) if user and user.is_authenticated else None,
            "groups": list(self.groups_joined),
        })

    async def disconnect(self, close_code):
        for group in list(self.groups_joined):
            try:
                await self.channel_layer.group_discard(group, self.channel_name)
            except Exception as e:
                logger.debug(f"Error discarding group {group}: {e}")
        self.groups_joined.clear()

    async def _join_group(self, group_name):
        if group_name and group_name not in self.groups_joined:
            await self.channel_layer.group_add(group_name, self.channel_name)
            self.groups_joined.add(group_name)

    async def receive_json(self, content):
        """Handle incoming messages from the client"""
        msg_type = content.get("type")

        # Heartbeat ping
        if msg_type == "ping":
            await self.send_json({"type": "pong", "timestamp": content.get("timestamp")})
            return

        # Client-initiated explicit subscription
        if msg_type == "subscribe":
            user_id = content.get("user_id")
            if user_id:
                await self._join_group(f"user_{user_id}")

            office_id = content.get("office_id")
            if office_id and str(office_id) != 'all':
                await self._join_group(f"office_{office_id}")

            role = content.get("role")
            if role in ["staff", "staff_admin", "admin", "super_admin"] or content.get("is_staff"):
                await self._join_group("orders_staff")
                await self._join_group("transactions_admin")

            if role == "super_admin" or content.get("is_superuser"):
                await self._join_group("global_super_admin")

            await self.send_json({
                "type": "subscribed",
                "groups": list(self.groups_joined),
            })
            return

        # Client broadcast relay (fallback or dev order notifications)
        if msg_type in ["broadcast_order", "canteen:order_transaction"]:
            action = content.get("action", "order_created")
            data = content.get("data", {})
            await self.channel_layer.group_send(
                "orders_staff",
                {
                    "type": "order_event",
                    "data": {
                        "action": action,
                        **data,
                    }
                }
            )

    # ---------------- Group Message Handlers ----------------

    async def order_event(self, event):
        """Receives order events from channel layer and forwards to client"""
        await self.send_json({
            "type": "order_update",
            **event.get("data", {})
        })

    async def menu_event(self, event):
        """Receives menu events from channel layer and forwards to client"""
        await self.send_json({
            "type": "menu_update",
            **event.get("data", {})
        })

    async def wallet_updated(self, event):
        """Receives wallet_updated events from channel layer and forwards to client"""
        await self.send_json({
            "type": "wallet_updated",
            "user_id": event.get("user_id"),
            "monthly_tokens": event.get("monthly_tokens", 0),
            "credited_tokens": event.get("credited_tokens", 0),
            "reason": event.get("reason", "Monthly Token Allocation"),
            "daily_limit": event.get("daily_limit"),
            "tokens_used_today": event.get("tokens_used_today", 0),
            "daily_remaining": event.get("daily_remaining"),
        })

    async def token_event(self, event):
        """Receives token events from channel layer and forwards to client"""
        await self.send_json({
            "type": "token_update",
            **event.get("data", {})
        })

    async def transaction_event(self, event):
        """Receives transaction events from channel layer and forwards to client"""
        await self.send_json({
            "type": "transaction_update",
            **event.get("data", {})
        })

    async def batch_event(self, event):
        """Receives batch allocation events from channel layer and forwards to client"""
        await self.send_json({
            "type": "batch_updated",
            **event.get("data", {})
        })

    async def claim_event(self, event):
        """Receives grocery claim events from channel layer and forwards to client"""
        await self.send_json({
            "type": "claim_updated",
            **event.get("data", {})
        })

    async def user_event(self, event):
        """Receives user/diner profile updates from channel layer and forwards to client"""
        await self.send_json({
            "type": "user_updated",
            **event.get("data", {})
        })

    async def domain_event(self, event):
        """Generic handler for lightweight JSON domain events"""
        event_type = event.get("event_type") or "domain_event"
        await self.send_json({
            "type": event_type,
            **event.get("data", {})
        })

