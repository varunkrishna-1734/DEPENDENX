"""Tiny in-process message bus (stands in for Kafka / RabbitMQ in this sample)."""
from collections import defaultdict
from typing import Callable

_subscribers: dict[str, list[Callable[[dict], None]]] = defaultdict(list)


def publish(topic: str, payload: dict) -> None:
    for handler in _subscribers[topic]:
        handler(payload)


def subscribe(topic: str):
    def register(fn):
        _subscribers[topic].append(fn)
        return fn

    return register
