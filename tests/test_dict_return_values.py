import pytest

from pydispatch import Dispatcher, DictProperty


@pytest.mark.parametrize('copy_on_change', [False, True])
@pytest.mark.parametrize('use_default', [False, True])
def test_pop_returns_removed_value_and_default(listener, copy_on_change, use_default):
    """Preserve dict return identity, exceptions and change notifications."""
    class Sender(Dispatcher):
        data = DictProperty(copy_on_change=copy_on_change)

    sender = Sender()
    sender.data['items'] = [1, 2]
    stored = sender.data['items']
    sender.bind(data=listener.on_prop)

    args = ('items', stored) if use_default else ('items',)
    assert sender.data.pop(*args) is stored
    assert sender.data == {}
    assert len(listener.property_events) == 1
    old = listener.property_event_kwargs[0]['old']
    assert old == ({'items':[1, 2]} if copy_on_change else None)
    assert listener.property_event_kwargs[0]['removed_keys'] == ['items']
    assert 'keys' not in listener.property_event_kwargs[0]

    fallback = object()
    assert sender.data.pop('missing', fallback) is fallback
    assert len(listener.property_events) == 2
    assert 'removed_keys' not in listener.property_event_kwargs[1]

    with pytest.raises(KeyError):
        sender.data.pop('missing')
    assert len(listener.property_events) == 2

    with pytest.raises(TypeError):
        sender.data.pop()
    assert len(listener.property_events) == 2


def test_dict_removals_report_removed_keys_without_copying(listener):
    class Sender(Dispatcher):
        data = DictProperty({'first': 1, 'second': 2, 'third': 3, 'fourth': 4})

    sender = Sender()
    sender.bind(data=listener.on_prop)

    del sender.data['first']
    assert sender.data.popitem() == ('fourth', 4)
    sender.data.clear()

    assert [event['removed_keys'] for event in listener.property_event_kwargs] == [
        ['first'], ['fourth'], ['second', 'third'],
    ]
    assert all(event['old'] is None for event in listener.property_event_kwargs)
    assert all('keys' not in event for event in listener.property_event_kwargs)

    sender.data.clear()
    assert 'removed_keys' not in listener.property_event_kwargs[-1]

    with pytest.raises(KeyError):
        del sender.data['first']
    with pytest.raises(KeyError):
        sender.data.popitem()
    assert len(listener.property_events) == 4


@pytest.mark.parametrize('copy_on_change', [False, True])
def test_setdefault_returns_inserted_or_existing_value(listener, copy_on_change):
    """Preserve inserted/existing return values and existing event behavior."""
    class Sender(Dispatcher):
        data = DictProperty(copy_on_change=copy_on_change)

    sender = Sender()
    sender.bind(data=listener.on_prop)
    default = object()

    assert sender.data.setdefault('key', default) is default
    assert sender.data['key'] is default
    assert len(listener.property_events) == 1
    old = listener.property_event_kwargs[0]['old']
    assert old == ({} if copy_on_change else None)

    assert sender.data.setdefault('key', object()) is default
    assert sender.data['key'] is default
    assert len(listener.property_events) == 2

    assert sender.data.setdefault('implicit') is None
    assert sender.data['implicit'] is None
    assert len(listener.property_events) == 3

    with pytest.raises(TypeError):
        sender.data.setdefault()
    assert len(listener.property_events) == 3
