import json
from django.test import TransactionTestCase
from channels.db import database_sync_to_async
from channels.testing import WebsocketCommunicator
from channels.layers import get_channel_layer
from canteen_backend.asgi import application
from api.models import CustomUser, Office
from api.ws_events import (
    broadcast_order_event,
    broadcast_menu_event,
    broadcast_token_event,
    broadcast_transaction_event,
)


class MockObject:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


@database_sync_to_async
def create_diner_without_cached_profile():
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
    user = CustomUser.objects.get(pk=user.pk)
    user.office_id = None
    return user, office.id


class WebSocketConsumerTests(TransactionTestCase):
    async def test_connect_and_ping(self):
        communicator = WebsocketCommunicator(application, "/ws/live/")
        connected, _ = await communicator.connect()
        self.assertTrue(connected)

        # First message is connection confirmation
        response = await communicator.receive_json_from()
        self.assertEqual(response.get("type"), "connected")

        # Send ping
        await communicator.send_json_to({"type": "ping", "timestamp": 12345})
        pong = await communicator.receive_json_from()
        self.assertEqual(pong.get("type"), "pong")
        self.assertEqual(pong.get("timestamp"), 12345)

        await communicator.disconnect()

    async def test_subscribe_and_receive_events(self):
        communicator = WebsocketCommunicator(application, "/ws/live/")
        connected, _ = await communicator.connect()
        self.assertTrue(connected)
        await communicator.receive_json_from()  # consume connected

        # Subscribe as staff with user_id 999
        await communicator.send_json_to({
            "type": "subscribe",
            "user_id": 999,
            "role": "staff"
        })
        sub_resp = await communicator.receive_json_from()
        self.assertEqual(sub_resp.get("type"), "subscribed")

        channel_layer = get_channel_layer()

        # 1. Test Order Broadcast to orders_staff
        await channel_layer.group_send(
            "orders_staff",
            {
                "type": "order_event",
                "data": {
                    "action": "order_created",
                    "order_id": 42,
                    "order_number": "EMP-042",
                    "status": "pending",
                    "total_tokens": 15,
                }
            }
        )
        order_msg = await communicator.receive_json_from()
        self.assertEqual(order_msg.get("type"), "order_update")
        self.assertEqual(order_msg.get("action"), "order_created")
        self.assertEqual(order_msg.get("order_id"), 42)

        # 2. Test Menu Broadcast to canteen_broadcast
        await channel_layer.group_send(
            "canteen_broadcast",
            {
                "type": "menu_event",
                "data": {
                    "action": "menu_item_created",
                    "name": "Masala Dosa",
                    "price": 2,
                    "is_available": True,
                }
            }
        )
        menu_msg = await communicator.receive_json_from()
        self.assertEqual(menu_msg.get("type"), "menu_update")
        self.assertEqual(menu_msg.get("name"), "Masala Dosa")

        # 3. Test Token Balance Update Broadcast to user_999
        await channel_layer.group_send(
            "user_999",
            {
                "type": "token_event",
                "data": {
                    "action": "balance_updated",
                    "user_id": 999,
                    "tokens": 75,
                }
            }
        )
        token_msg = await communicator.receive_json_from()
        self.assertEqual(token_msg.get("type"), "token_update")
        self.assertEqual(token_msg.get("tokens"), 75)
        self.assertEqual(token_msg.get("user_id"), 999)

        # 4. Test Transaction Broadcast to transactions_admin
        await channel_layer.group_send(
            "transactions_admin",
            {
                "type": "transaction_event",
                "data": {
                    "action": "transaction_created",
                    "transaction_id": 10,
                    "amount_tokens": 15,
                }
            }
        )
        tx_msg = await communicator.receive_json_from()
        self.assertEqual(tx_msg.get("type"), "transaction_update")
        self.assertEqual(tx_msg.get("transaction_id"), 10)

        await communicator.disconnect()

    async def test_session_user_joins_office_group_without_async_db_error(self):
        user, office_id = await create_diner_without_cached_profile()
        communicator = WebsocketCommunicator(application, "/ws/live/")
        communicator.scope["user"] = user

        connected, _ = await communicator.connect()
        self.assertTrue(connected)

        response = await communicator.receive_json_from()
        self.assertEqual(response.get("type"), "connected")
        self.assertIn(f"office_{office_id}", response.get("groups", []))

        await communicator.disconnect()
