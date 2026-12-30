"""
:class:`Property` objects can be defined on subclasses of
:class:`~pydispatch.dispatch.Dispatcher` to create instance attributes that act
as events when their values change

.. doctest:: properties_module

    >>> from pydispatch import Dispatcher, Property

    >>> class Foo(Dispatcher):
    ...     name = Property()
    ...     value = Property()
    ...     def __str__(self):
    ...         return self.__class__.__name__

    >>> class Listener(object):
    ...     def on_foo_name(self, instance, value, **kwargs):
    ...         print("{}'s name is {}".format(instance, value))
    ...     def on_foo_value(self, instance, value, **kwargs):
    ...         print('{} = {}'.format(instance, value))

    >>> foo_obj = Foo()
    >>> listener_obj = Listener()
    >>> foo_obj.bind(name=listener_obj.on_foo_name, value=listener_obj.on_foo_value)

    >>> foo_obj.name = 'bar'
    Foo's name is bar
    >>> foo_obj.value = 42
    Foo = 42

Type checking is not enforced, so values can be any valid python type.
Values are however checked for equality to avoid dispatching events for no
reason. If custom objects are used as values, they must be able to support
equality checking. In most cases, this will be handled automatically.
"""

import builtins
from abc import ABC, abstractmethod
from collections.abc import Iterable, Iterator
from typing import TYPE_CHECKING, Self
from weakref import ReferenceType, ref

from pydispatch.utils import InformativeWVDict

__all__ = ['DictProperty', 'ListProperty', 'Property']


def _iter_update_items(other) -> Iterator[tuple[object, object]]:
    if hasattr(other, 'keys'):
        for key in other.keys():  # noqa: SIM118 - mapping need not be iterable
            yield key, other[key]
    else:
        for pair in other:
            yield from dict([pair]).items()


class Property:
    """Defined on the class level to create an observable attribute

    Args:
        default (Optional): If supplied, this will be the default value of the
            Property for all instances of the class. Otherwise :obj:`None`

    Attributes:
        name (str): The name of the Property as defined in the class definition.
            This will match the attribute name for the
            :class:`~pydispatch.dispatch.Dispatcher` instance.

    """
    def __init__(self, default=None):
        self._name = ''
        self.default = default
        self.__storage = {}
        self.__weakrefs = InformativeWVDict(del_callback=self._on_weakref_fin)
    @property
    def name(self):
        return self._name
    def __set_name__(self, owner, name):
        self._name = name
    def _add_instance(self, obj):
        self.__storage[id(obj)] = self._build_default(obj)
        self.__weakrefs[id(obj)] = obj
    def _build_default(self, obj):
        return self.default
    def _del_instance(self, obj):
        del self.__storage[id(obj)]
    def _on_weakref_fin(self, obj_id):
        if obj_id in self.__storage:
            del self.__storage[obj_id]
    def __get__(self, obj, objcls=None):
        if obj is None:
            return self
        obj_id = id(obj)
        if obj_id not in self.__storage:
            self._add_instance(obj)
        return self.__storage[obj_id]
    def __set__(self, obj, value):
        obj_id = id(obj)
        if obj_id not in self.__storage:
            self._add_instance(obj)
        current = self.__storage[obj_id]
        if current == value:
            return
        self.__storage[obj_id] = value
        self._on_change(obj, current, value)
    def _on_change(self, obj, old, value, **kwargs):
        """Called internally to emit changes from the instance object

        The keyword arguments here will be passed to callbacks through the
        instance object's :meth:`~pydispatch.dispatch.Dispatcher.emit` method.

        Keyword Args:
            property: The :class:`Property` instance. This is useful if multiple
                properties are bound to the same callback. The attribute name
            keys (optional): Keys or indices added or changed by a container
                operation that reports them. Removed keys are excluded.
            removed_keys (optional): Keys removed from the top-level
                :class:`DictProperty` value by ``del``, :meth:`dict.pop`,
                :meth:`dict.popitem`, or :meth:`dict.clear`. This list is
                available even when ``copy_on_change`` is disabled.
                Nested removals do not include this argument.

        """
        kwargs['property'] = self
        obj.emit(self.name, obj, value, old=old, **kwargs)
    def __repr__(self):
        return f'<{self.__class__}: {self}>'
    def __str__(self):
        return self.name

class ListProperty(Property):
    """Property with a :class:`list` type value

    Args:
        default (Optional): If supplied, this will be the default value of the
            Property for all instances of the class. Otherwise :obj:`None`
        copy_on_change (bool, optional): If :obj:`True`, the list will be copied
            when contents are modified. This can be useful for observing the
            original state of the list from within callbacks. The copied
            (original) state will be available from the keyword argument 'old'.
            The default is :obj:`False` (for performance and memory reasons).

    Changes to the contents of the list are able to be observed through
    :class:`ObservableList`.

    .. versionchanged:: 0.3.0
        Each instance's observable default is initialized when the property
        is registered, and no longer retains the instance.
    """
    def __init__(self, default=None, copy_on_change=False):
        if default is None:
            default = []
        self.copy_on_change = copy_on_change
        super().__init__(default)
    def _build_default(self, obj):
        default = self.default[:]
        return ObservableList(default, _owner_ref=ref(obj), property=self)
    def __set__(self, obj, value):
        value = ObservableList(value, _owner_ref=ref(obj), property=self)
        super().__set__(obj, value)
    def __get__(self, obj, objcls=None):
        if obj is None:
            return self
        value = super().__get__(obj, objcls)
        if not isinstance(value, ObservableList):
            value = ObservableList(value, _owner_ref=ref(obj), property=self)
            self._Property__storage[id(obj)] = value  # type: ignore[attr-defined]
        return value

class DictProperty(Property):
    """Property with a :class:`dict` type value

    Args:
        default (Optional): If supplied, this will be the default value of the
            Property for all instances of the class. Otherwise :obj:`None`
        copy_on_change (bool, optional): If :obj:`True`, the dict will be copied
            when contents are modified. This can be useful for observing the
            original state of the dict from within callbacks. The copied
            (original) state will be available from the keyword argument 'old'.
            The default is :obj:`False` (for performance and memory reasons).

    Changes to the contents of the dict are able to be observed through
    :class:`ObservableDict`.

    .. versionchanged:: 0.3.0
        Each instance's observable default is initialized when the property
        is registered, and no longer retains the instance.
    """
    def __init__(self, default=None, copy_on_change=False):
        if default is None:
            default = {}
        self.copy_on_change = copy_on_change
        super().__init__(default)
    def _build_default(self, obj):
        default = self.default.copy()
        return ObservableDict(default, _owner_ref=ref(obj), property=self)
    def __set__(self, obj, value):
        value = ObservableDict(value, _owner_ref=ref(obj), property=self)
        super().__set__(obj, value)
    def __get__(self, obj, objcls=None):
        if obj is None:
            return self
        value = super().__get__(obj, objcls)
        if not isinstance(value, ObservableDict):
            value = ObservableDict(value, _owner_ref=ref(obj), property=self)
            self._Property__storage[id(obj)] = value  # type: ignore[attr-defined]
        return value

class Observable(ABC):
    """Mixin used by :class:`ObservableList` and :class:`ObservableDict`
    to emit changes and build other observables

    When an item is added to an observable container (a subclass of Observable)
    it is type-checked and, if possible replaced by an observable version of it.

    In other words, if a dict is added to a :class:`ObservableDict`, it is
    copied and replaced by another :class:`ObservableDict`. This allows nested
    containers to be observed and their changes to be tracked.

    .. versionchanged:: 0.3.0
        Property-owned observables hold their owner weakly. After the owner is
        collected, ``obj`` is :obj:`None` and a mutation that would notify the
        owner raises :class:`ReferenceError`.
    """
    # Concrete containers initialize these fields; the mixin has no values of its own.
    if TYPE_CHECKING:
        parent_observable: 'Observable | None'
        property: 'ListProperty | DictProperty | None'
        _owner_ref: 'ReferenceType[object] | None'
        _obj: object
        copy_on_change: bool
        _init_complete: bool

    @builtins.property
    def obj(self) -> object:
        if self._owner_ref is not None:
            return self._owner_ref()
        return self._obj

    @obj.setter
    def obj(self, value: object) -> None:
        self._owner_ref = None
        self._obj = value

    @abstractmethod
    def copy(self) -> list[object] | dict[object, object]:
        """Return a shallow copy of the concrete container."""
        raise NotImplementedError

    def _build_observable(self, item):
        if isinstance(item, list):
            item = ObservableList(item, parent=self)
        elif isinstance(item, dict):
            item = ObservableDict(item, parent=self)
        return item
    def _get_copy_or_none(self):
        p = self.parent_observable
        if p is not None:
            return p._get_copy_or_none()
        if not self.copy_on_change:
            return None
        return self._deepcopy()
    def _deepcopy(self):
        if isinstance(self, list):
            result = self.copy()
            for index, item in enumerate(self):
                if isinstance(item, Observable):
                    result[index] = item._deepcopy()
            return result
        if isinstance(self, dict):
            dict_result = self.copy()
            for key, item in self.items():
                if isinstance(item, Observable):
                    dict_result[key] = item._deepcopy()
            return dict_result
        raise TypeError('Observable must be a list or dict')
    def _emit_change(self, **kwargs):
        if not self._init_complete:
            return
        old = kwargs.pop('old')
        p = self.parent_observable
        if p is not None:
            p._emit_change(old=old)
            return
        obj = self.obj
        if self._owner_ref is not None and obj is None:
            raise ReferenceError('The observable property owner no longer exists')
        property_instance = self.property
        if property_instance is None:
            raise AttributeError("'NoneType' object has no attribute '_on_change'")
        property_instance._on_change(obj, old, self, **kwargs)

class ObservableList(list, Observable):
    """A :class:`list` subclass that tracks changes to its contents

    Note:
        This class is for internal use and not intended to be used directly
    """
    def __init__(self, initlist=None, **kwargs):
        self._init_complete = False
        super().__init__()
        self.property = kwargs.get('property')
        self._owner_ref = kwargs.get('_owner_ref')
        self._obj = kwargs.get('obj') if self._owner_ref is None else None
        self.parent_observable = kwargs.get('parent')
        if self.property is not None:
            self.copy_on_change = self.property.copy_on_change
        else:
            self.copy_on_change = False
        if initlist is not None:
            self.extend(initlist)
        self._init_complete = True
    def __setitem__(self, key, item):
        old = self._get_copy_or_none()
        item = self._build_observable(item)
        super().__setitem__(key, item)
        self._emit_change(keys=[key], old=old)
    def __delitem__(self, key):
        old = self._get_copy_or_none()
        super().__delitem__(key)
        self._emit_change(old=old)
    def clear(self):
        old = self._get_copy_or_none()
        super().clear()
        self._emit_change(old=old)
    def __iadd__(self, other: Iterable[object]) -> Self:  # type: ignore[misc]
        # Mypy cannot compare this signature against list.__add__'s overloads.
        other = self._build_observable(other)
        self.extend(other)
        return self
    def append(self, item):
        old = self._get_copy_or_none()
        item = self._build_observable(item)
        super().append(item)
        self._emit_change(old=old)
    def extend(self, other):
        old = self._get_copy_or_none()
        init = self._init_complete
        self._init_complete = False
        for item in other:
            self.append(item)
        if init:
            self._init_complete = True
        self._emit_change(old=old)
    def remove(self, *args):
        old = self._get_copy_or_none()
        super().remove(*args)
        self._emit_change(old=old)

class ObservableDict(dict, Observable):
    """A :class:`dict` subclass that tracks changes to its contents

    Note:
        This class is for internal use and not intended to be used directly
    """
    def __init__(self, initdict=None, **kwargs):
        self._init_complete = False
        super().__init__()
        self.property = kwargs.get('property')
        self._owner_ref = kwargs.get('_owner_ref')
        self._obj = kwargs.get('obj') if self._owner_ref is None else None
        self.parent_observable = kwargs.get('parent')
        if self.property is not None:
            self.copy_on_change = self.property.copy_on_change
        else:
            self.copy_on_change = False
        if initdict is not None:
            self.update(initdict)
        self._init_complete = True
    def __setitem__(self, key, item):
        old = self._get_copy_or_none()
        item = self._build_observable(item)
        super().__setitem__(key, item)
        self._emit_change(keys=[key], old=old)
    def __delitem__(self, key):
        old = self._get_copy_or_none()
        super().__delitem__(key)
        self._emit_change(removed_keys=[key], old=old)
    def update(self, *args: object, **kwargs: object) -> None:
        """Update from a mapping, iterable of pairs, and/or keyword arguments.

        A successful update emits one change notification. If an input raises
        after changing entries, the partial changes emit one notification before
        the error propagates. The ``old`` value is a copy only when
        ``copy_on_change`` is enabled.

        .. versionchanged:: 0.3.0
            Accept the same input forms as :meth:`dict.update`. The ``other``
            keyword is now treated as a dictionary key, not an input mapping.
        """
        if len(args) > 1:
            raise TypeError(f'update expected at most 1 argument, got {len(args)}')
        old = self._get_copy_or_none()
        init = self._init_complete
        self._init_complete = False
        keys = set()
        completed = False
        try:
            if args:
                for key, val in _iter_update_items(args[0]):
                    if key in self and self[key] == val:
                        continue
                    self[key] = val
                    keys.add(key)
            for key, val in kwargs.items():
                if key in self and self[key] == val:
                    continue
                self[key] = val
                keys.add(key)
            completed = True
        finally:
            self._init_complete = init
            if completed or keys:
                self._emit_change(keys=list(keys), old=old)
    def clear(self):
        old = self._get_copy_or_none()
        removed_keys = list(self)
        super().clear()
        if removed_keys:
            self._emit_change(removed_keys=removed_keys, old=old)
        else:
            self._emit_change(old=old)
    def pop(self, *args):
        """Return the removed value or default after emitting a change event."""
        old = self._get_copy_or_none()
        if len(args) == 2:
            key, default = args
            missing = object()
            value = super().pop(key, missing)
            if value is missing:
                self._emit_change(old=old)
                return default
        else:
            value = super().pop(*args)
        self._emit_change(removed_keys=[args[0]], old=old)
        return value
    def popitem(self):
        old = self._get_copy_or_none()
        key, value = super().popitem()
        self._emit_change(removed_keys=[key], old=old)
        return key, value
    def setdefault(self, *args):
        """Return the existing or inserted value and notify on successful calls."""
        old = self._get_copy_or_none()
        value = super().setdefault(*args)
        self._emit_change(old=old)
        return value
