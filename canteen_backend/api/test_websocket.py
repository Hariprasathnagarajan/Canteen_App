from django.test import TransactionTestCase
from channels.db import database_sync_to_async
from channels.testing import WebsocketCommunicator
from channels.layers import get_channel_layer

from canteen_backend.asgi import application
from api.models import CustomUser, Office


@database_sync_to_async
def create_staff_user():
    office = Office.objects.create(name='WS Office', code='WSO')
    return CustomUser.objects.create_user(
        username='ws_staff',
        password='Password123!',
        role='staff',
        office=office,
        user_id='WSS001',
    )


@database_sync_to_async
def create_employee_without_cached_office():
    CustomUser.objects.create_superuser(
        username='ws_bootstrap_admin',
        email='ws-admin@example.com',
        password='Password123!',
        role='super_admin',
        user_id='WSA001',
    )
    office = Office.objects.create(name='WS Office', code='WSO')
    user = CustomUser.objects.create_user(
        username='ws_employee',
        password='Password123!',
        role='employee',
        office=office,
        user_id='WSE001',
    )
    return user, office.id


class WebSocketConsumerTests(TransactionTestCase):
    async def test_anonymous_connection_is_rejected(self):
        communicator = WebsocketCommunicator(application, '/ws/live/')
        connected, _ = await communicator.connect()
        self.assertFalse(connected)

    async def test_authenticated_user_can_connect_and_ping(self):
        communicator = WebsocketCommunicator(application, '/ws/live/')
        communicator.scope['user'] = await create_staff_user()
        connected, _ = await communicator.connect()
        self.assertTrue(connected)

        connected_message = await communicator.receive_json_from()
        self.assertEqual(connected_message.get('type'), 'connected')

        await communicator.send_json_to({'type': 'ping', 'timestamp': 12345})
        pong = await communicator.receive_json_from()
        self.assertEqual(pong.get('type'), 'pong')
        self.assertEqual(pong.get('timestamp'), 12345)
        await communicator.disconnect()

    async def test_only_menu_and_order_events_are_forwarded(self):
        communicator = WebsocketCommunicator(application, '/ws/live/')
        communicator.scope['user'] = await create_staff_user()
        connected, _ = await communicator.connect()
        self.assertTrue(connected)
        await communicator.receive_json_from()

        channel_layer = get_channel_layer()
        await channel_layer.group_send(
            'orders_staff',
            {
                'type': 'order_event',
                'data': {
                    'action': 'order_created',
                    'order_id': 42,
                    'order_number': 'EMP-042',
                    'status': 'pending',
                    'total_tokens': 15,
                    'wallet': {'monthly_tokens': 85},
                },
            },
        )
        order_message = await communicator.receive_json_from()
        self.assertEqual(order_message.get('type'), 'order_updated')
        self.assertEqual(order_message.get('action'), 'order_created')
        self.assertEqual(order_message.get('order_id'), 42)
        self.assertEqual(order_message.get('wallet'), {'monthly_tokens': 85})

        await channel_layer.group_send(
            'canteen_broadcast',
            {
                'type': 'menu_event',
                'data': {
                    'action': 'menu_item_created',
                    'name': 'Masala Dosa',
                    'price': 2,
                    'is_available': True,
                },
            },
        )
        menu_message = await communicator.receive_json_from()
        self.assertEqual(menu_message.get('type'), 'menu_updated')
        self.assertEqual(menu_message.get('name'), 'Masala Dosa')
        await communicator.disconnect()

    async def test_authenticated_user_joins_only_menu_and_order_groups(self):
        user, office_id = await create_employee_without_cached_office()
        communicator = WebsocketCommunicator(application, '/ws/live/')
        communicator.scope['user'] = user

        connected, _ = await communicator.connect()
        self.assertTrue(connected)

        response = await communicator.receive_json_from()
        self.assertEqual(response.get('type'), 'connected')
        groups = response.get('groups', [])
        self.assertIn('canteen_broadcast', groups)
        self.assertIn(f'user_{user.id}', groups)
        self.assertNotIn('orders_staff', groups)
        self.assertFalse(any(group.startswith('office_') for group in groups))
        await communicator.disconnect()
