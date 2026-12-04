import logging
from urllib.parse import parse_qs

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer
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

            return CustomUser.objects.filter(
                id=user_id,
                is_active=True,
                is_deleted=False,
            ).first()
    except Exception as error:
        logger.debug('Realtime JWT authentication failed: %s', error)
    return None


class CanteenConsumer(AsyncJsonWebsocketConsumer):
    """Authenticated realtime consumer for food menu and order changes only."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.groups_joined = set()

    async def connect(self):
        user = self.scope.get('user')
        if not user or not user.is_authenticated:
            query_string = self.scope.get('query_string', b'').decode('utf-8')
            params = parse_qs(query_string)
            tokens = params.get('token') or params.get('access_token')
            if tokens:
                user = await get_user_from_token(tokens[0])

        if not user or not user.is_authenticated:
            await self.close(code=4401)
            return

        self.scope['user'] = user
        role = getattr(user, 'role', '')
        await self._join_group('canteen_broadcast')
        await self._join_group(f'user_{user.id}')

        if role in ['staff', 'staff_admin', 'admin', 'super_admin']:
            await self._join_group('orders_staff')

        await self.accept()
        await self.send_json({
            'type': 'connected',
            'user_id': user.id,
            'groups': list(self.groups_joined),
        })

    async def disconnect(self, close_code):
        for group in list(self.groups_joined):
            try:
                await self.channel_layer.group_discard(group, self.channel_name)
            except Exception:
                logger.exception('Could not leave realtime group %s.', group)
        self.groups_joined.clear()

    async def _join_group(self, group_name):
        if group_name and group_name not in self.groups_joined:
            await self.channel_layer.group_add(group_name, self.channel_name)
            self.groups_joined.add(group_name)

    async def receive_json(self, content):
        if content.get('type') == 'ping':
            await self.send_json({'type': 'pong', 'timestamp': content.get('timestamp')})

    async def order_event(self, event):
        await self.send_json({'type': 'order_updated', **event.get('data', {})})

    async def menu_event(self, event):
        await self.send_json({'type': 'menu_updated', **event.get('data', {})})
