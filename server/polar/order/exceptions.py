# Shared exceptions let subscription code import them without a circular service dependency.

from polar.exceptions import PolarError
from polar.models import Subscription


class OrderError(PolarError): ...


class NoPendingBillingEntries(OrderError):
    def __init__(self, subscription: Subscription) -> None:
        self.subscription = subscription
        message = (
            f"No pending billing entries found for subscription {subscription.id}."
        )
        super().__init__(message)