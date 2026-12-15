import factory
from django.contrib.auth import get_user_model
from factory.django import DjangoModelFactory

from inventory.models import StockItem

PASSWORD = "pw12345!-long"


class UserFactory(DjangoModelFactory):
    class Meta:
        model = get_user_model()

    username = factory.Sequence(lambda n: f"user{n}")
    email = factory.LazyAttribute(lambda o: f"{o.username}@example.com")

    @classmethod
    def _create(cls, model_class, *args, **kwargs):
        password = kwargs.pop("password", PASSWORD)
        return model_class.objects.create_user(*args, password=password, **kwargs)


class StockItemFactory(DjangoModelFactory):
    class Meta:
        model = StockItem

    book_id = factory.Sequence(lambda n: n + 1)
    title = factory.Sequence(lambda n: f"Book {n + 1}")
    quantity_on_hand = 10
    quantity_reserved = 0
    reorder_level = 2
