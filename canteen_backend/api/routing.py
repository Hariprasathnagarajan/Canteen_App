from django.urls import re_path
from . import consumers

websocket_urlpatterns = [
    re_path(r'^ws/live/?$', consumers.CanteenConsumer.as_asgi()),
    re_path(r'^ws/canteen/?$', consumers.CanteenConsumer.as_asgi()),
]

