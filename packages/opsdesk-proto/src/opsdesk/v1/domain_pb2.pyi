from google.protobuf.internal import containers as _containers
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import Any as _Any, ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class Address(_message.Message):
    __slots__ = ("address1", "address2", "city", "state", "country", "zip")
    ADDRESS1_FIELD_NUMBER: _ClassVar[int]
    ADDRESS2_FIELD_NUMBER: _ClassVar[int]
    CITY_FIELD_NUMBER: _ClassVar[int]
    STATE_FIELD_NUMBER: _ClassVar[int]
    COUNTRY_FIELD_NUMBER: _ClassVar[int]
    ZIP_FIELD_NUMBER: _ClassVar[int]
    address1: str
    address2: str
    city: str
    state: str
    country: str
    zip: str
    def __init__(self, address1: _Optional[str] = ..., address2: _Optional[str] = ..., city: _Optional[str] = ..., state: _Optional[str] = ..., country: _Optional[str] = ..., zip: _Optional[str] = ...) -> None: ...

class StartEpisodeRequest(_message.Message):
    __slots__ = ("episode_id",)
    EPISODE_ID_FIELD_NUMBER: _ClassVar[int]
    episode_id: str
    def __init__(self, episode_id: _Optional[str] = ...) -> None: ...

class StartEpisodeResponse(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class EndEpisodeRequest(_message.Message):
    __slots__ = ("episode_id",)
    EPISODE_ID_FIELD_NUMBER: _ClassVar[int]
    episode_id: str
    def __init__(self, episode_id: _Optional[str] = ...) -> None: ...

class EndEpisodeResponse(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class FindUserIdByEmailRequest(_message.Message):
    __slots__ = ("episode_id", "email")
    EPISODE_ID_FIELD_NUMBER: _ClassVar[int]
    EMAIL_FIELD_NUMBER: _ClassVar[int]
    episode_id: str
    email: str
    def __init__(self, episode_id: _Optional[str] = ..., email: _Optional[str] = ...) -> None: ...

class FindUserIdByEmailResponse(_message.Message):
    __slots__ = ("result_json",)
    RESULT_JSON_FIELD_NUMBER: _ClassVar[int]
    result_json: str
    def __init__(self, result_json: _Optional[str] = ...) -> None: ...

class FindUserIdByNameZipRequest(_message.Message):
    __slots__ = ("episode_id", "first_name", "last_name", "zip")
    EPISODE_ID_FIELD_NUMBER: _ClassVar[int]
    FIRST_NAME_FIELD_NUMBER: _ClassVar[int]
    LAST_NAME_FIELD_NUMBER: _ClassVar[int]
    ZIP_FIELD_NUMBER: _ClassVar[int]
    episode_id: str
    first_name: str
    last_name: str
    zip: str
    def __init__(self, episode_id: _Optional[str] = ..., first_name: _Optional[str] = ..., last_name: _Optional[str] = ..., zip: _Optional[str] = ...) -> None: ...

class FindUserIdByNameZipResponse(_message.Message):
    __slots__ = ("result_json",)
    RESULT_JSON_FIELD_NUMBER: _ClassVar[int]
    result_json: str
    def __init__(self, result_json: _Optional[str] = ...) -> None: ...

class GetUserDetailsRequest(_message.Message):
    __slots__ = ("episode_id", "user_id")
    EPISODE_ID_FIELD_NUMBER: _ClassVar[int]
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    episode_id: str
    user_id: str
    def __init__(self, episode_id: _Optional[str] = ..., user_id: _Optional[str] = ...) -> None: ...

class GetUserDetailsResponse(_message.Message):
    __slots__ = ("result_json",)
    RESULT_JSON_FIELD_NUMBER: _ClassVar[int]
    result_json: str
    def __init__(self, result_json: _Optional[str] = ...) -> None: ...

class ModifyUserAddressRequest(_message.Message):
    __slots__ = ("episode_id", "user_id", "address")
    EPISODE_ID_FIELD_NUMBER: _ClassVar[int]
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    ADDRESS_FIELD_NUMBER: _ClassVar[int]
    episode_id: str
    user_id: str
    address: Address
    def __init__(self, episode_id: _Optional[str] = ..., user_id: _Optional[str] = ..., address: _Optional[_Union[Address, _Mapping[_Any, _Any]]] = ...) -> None: ...

class ModifyUserAddressResponse(_message.Message):
    __slots__ = ("result_json",)
    RESULT_JSON_FIELD_NUMBER: _ClassVar[int]
    result_json: str
    def __init__(self, result_json: _Optional[str] = ...) -> None: ...

class GetOrderDetailsRequest(_message.Message):
    __slots__ = ("episode_id", "order_id")
    EPISODE_ID_FIELD_NUMBER: _ClassVar[int]
    ORDER_ID_FIELD_NUMBER: _ClassVar[int]
    episode_id: str
    order_id: str
    def __init__(self, episode_id: _Optional[str] = ..., order_id: _Optional[str] = ...) -> None: ...

class GetOrderDetailsResponse(_message.Message):
    __slots__ = ("result_json",)
    RESULT_JSON_FIELD_NUMBER: _ClassVar[int]
    result_json: str
    def __init__(self, result_json: _Optional[str] = ...) -> None: ...

class GetProductDetailsRequest(_message.Message):
    __slots__ = ("episode_id", "product_id")
    EPISODE_ID_FIELD_NUMBER: _ClassVar[int]
    PRODUCT_ID_FIELD_NUMBER: _ClassVar[int]
    episode_id: str
    product_id: str
    def __init__(self, episode_id: _Optional[str] = ..., product_id: _Optional[str] = ...) -> None: ...

class GetProductDetailsResponse(_message.Message):
    __slots__ = ("result_json",)
    RESULT_JSON_FIELD_NUMBER: _ClassVar[int]
    result_json: str
    def __init__(self, result_json: _Optional[str] = ...) -> None: ...

class GetItemDetailsRequest(_message.Message):
    __slots__ = ("episode_id", "item_id")
    EPISODE_ID_FIELD_NUMBER: _ClassVar[int]
    ITEM_ID_FIELD_NUMBER: _ClassVar[int]
    episode_id: str
    item_id: str
    def __init__(self, episode_id: _Optional[str] = ..., item_id: _Optional[str] = ...) -> None: ...

class GetItemDetailsResponse(_message.Message):
    __slots__ = ("result_json",)
    RESULT_JSON_FIELD_NUMBER: _ClassVar[int]
    result_json: str
    def __init__(self, result_json: _Optional[str] = ...) -> None: ...

class ListAllProductTypesRequest(_message.Message):
    __slots__ = ("episode_id",)
    EPISODE_ID_FIELD_NUMBER: _ClassVar[int]
    episode_id: str
    def __init__(self, episode_id: _Optional[str] = ...) -> None: ...

class ListAllProductTypesResponse(_message.Message):
    __slots__ = ("result_json",)
    RESULT_JSON_FIELD_NUMBER: _ClassVar[int]
    result_json: str
    def __init__(self, result_json: _Optional[str] = ...) -> None: ...

class ModifyPendingOrderAddressRequest(_message.Message):
    __slots__ = ("episode_id", "order_id", "address")
    EPISODE_ID_FIELD_NUMBER: _ClassVar[int]
    ORDER_ID_FIELD_NUMBER: _ClassVar[int]
    ADDRESS_FIELD_NUMBER: _ClassVar[int]
    episode_id: str
    order_id: str
    address: Address
    def __init__(self, episode_id: _Optional[str] = ..., order_id: _Optional[str] = ..., address: _Optional[_Union[Address, _Mapping[_Any, _Any]]] = ...) -> None: ...

class ModifyPendingOrderAddressResponse(_message.Message):
    __slots__ = ("result_json",)
    RESULT_JSON_FIELD_NUMBER: _ClassVar[int]
    result_json: str
    def __init__(self, result_json: _Optional[str] = ...) -> None: ...

class ModifyPendingOrderItemsRequest(_message.Message):
    __slots__ = ("episode_id", "order_id", "item_ids", "new_item_ids", "payment_method_id")
    EPISODE_ID_FIELD_NUMBER: _ClassVar[int]
    ORDER_ID_FIELD_NUMBER: _ClassVar[int]
    ITEM_IDS_FIELD_NUMBER: _ClassVar[int]
    NEW_ITEM_IDS_FIELD_NUMBER: _ClassVar[int]
    PAYMENT_METHOD_ID_FIELD_NUMBER: _ClassVar[int]
    episode_id: str
    order_id: str
    item_ids: _containers.RepeatedScalarFieldContainer[str]
    new_item_ids: _containers.RepeatedScalarFieldContainer[str]
    payment_method_id: str
    def __init__(self, episode_id: _Optional[str] = ..., order_id: _Optional[str] = ..., item_ids: _Optional[_Iterable[str]] = ..., new_item_ids: _Optional[_Iterable[str]] = ..., payment_method_id: _Optional[str] = ...) -> None: ...

class ModifyPendingOrderItemsResponse(_message.Message):
    __slots__ = ("result_json",)
    RESULT_JSON_FIELD_NUMBER: _ClassVar[int]
    result_json: str
    def __init__(self, result_json: _Optional[str] = ...) -> None: ...

class ExchangeDeliveredOrderItemsRequest(_message.Message):
    __slots__ = ("episode_id", "order_id", "item_ids", "new_item_ids", "payment_method_id")
    EPISODE_ID_FIELD_NUMBER: _ClassVar[int]
    ORDER_ID_FIELD_NUMBER: _ClassVar[int]
    ITEM_IDS_FIELD_NUMBER: _ClassVar[int]
    NEW_ITEM_IDS_FIELD_NUMBER: _ClassVar[int]
    PAYMENT_METHOD_ID_FIELD_NUMBER: _ClassVar[int]
    episode_id: str
    order_id: str
    item_ids: _containers.RepeatedScalarFieldContainer[str]
    new_item_ids: _containers.RepeatedScalarFieldContainer[str]
    payment_method_id: str
    def __init__(self, episode_id: _Optional[str] = ..., order_id: _Optional[str] = ..., item_ids: _Optional[_Iterable[str]] = ..., new_item_ids: _Optional[_Iterable[str]] = ..., payment_method_id: _Optional[str] = ...) -> None: ...

class ExchangeDeliveredOrderItemsResponse(_message.Message):
    __slots__ = ("result_json",)
    RESULT_JSON_FIELD_NUMBER: _ClassVar[int]
    result_json: str
    def __init__(self, result_json: _Optional[str] = ...) -> None: ...

class CancelPendingOrderRequest(_message.Message):
    __slots__ = ("episode_id", "order_id", "reason")
    EPISODE_ID_FIELD_NUMBER: _ClassVar[int]
    ORDER_ID_FIELD_NUMBER: _ClassVar[int]
    REASON_FIELD_NUMBER: _ClassVar[int]
    episode_id: str
    order_id: str
    reason: str
    def __init__(self, episode_id: _Optional[str] = ..., order_id: _Optional[str] = ..., reason: _Optional[str] = ...) -> None: ...

class CancelPendingOrderResponse(_message.Message):
    __slots__ = ("result_json",)
    RESULT_JSON_FIELD_NUMBER: _ClassVar[int]
    result_json: str
    def __init__(self, result_json: _Optional[str] = ...) -> None: ...

class ReturnDeliveredOrderItemsRequest(_message.Message):
    __slots__ = ("episode_id", "order_id", "item_ids", "payment_method_id")
    EPISODE_ID_FIELD_NUMBER: _ClassVar[int]
    ORDER_ID_FIELD_NUMBER: _ClassVar[int]
    ITEM_IDS_FIELD_NUMBER: _ClassVar[int]
    PAYMENT_METHOD_ID_FIELD_NUMBER: _ClassVar[int]
    episode_id: str
    order_id: str
    item_ids: _containers.RepeatedScalarFieldContainer[str]
    payment_method_id: str
    def __init__(self, episode_id: _Optional[str] = ..., order_id: _Optional[str] = ..., item_ids: _Optional[_Iterable[str]] = ..., payment_method_id: _Optional[str] = ...) -> None: ...

class ReturnDeliveredOrderItemsResponse(_message.Message):
    __slots__ = ("result_json",)
    RESULT_JSON_FIELD_NUMBER: _ClassVar[int]
    result_json: str
    def __init__(self, result_json: _Optional[str] = ...) -> None: ...

class ModifyPendingOrderPaymentRequest(_message.Message):
    __slots__ = ("episode_id", "order_id", "payment_method_id")
    EPISODE_ID_FIELD_NUMBER: _ClassVar[int]
    ORDER_ID_FIELD_NUMBER: _ClassVar[int]
    PAYMENT_METHOD_ID_FIELD_NUMBER: _ClassVar[int]
    episode_id: str
    order_id: str
    payment_method_id: str
    def __init__(self, episode_id: _Optional[str] = ..., order_id: _Optional[str] = ..., payment_method_id: _Optional[str] = ...) -> None: ...

class ModifyPendingOrderPaymentResponse(_message.Message):
    __slots__ = ("result_json",)
    RESULT_JSON_FIELD_NUMBER: _ClassVar[int]
    result_json: str
    def __init__(self, result_json: _Optional[str] = ...) -> None: ...
