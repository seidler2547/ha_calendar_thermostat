"""Test the timer which adds heating to the schedule."""

from datetime import datetime

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import async_fire_time_changed

from custom_components.calendar_climate.const import (
    CONF_END_HVAC_MODE,
    CONF_TIMER_ENTITY,
    END_PREVIOUS,
)

from .conftest import (
    END_CALLS,
    EVENT_CALLS,
    HALL,
    SENSOR,
    STAGE,
    TIMER,
    FakeClimates,
    MockCalendar,
    TimerService,
    at,
    meeting,
    move,
    setup,
)


async def elapse(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, when: datetime
) -> None:
    """Move the clock and run what is due, like the end of the timer."""
    freezer.move_to(when)
    async_fire_time_changed(hass, when)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_timer_starts_and_ends_the_heating(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    calendar: MockCalendar,
    climates: FakeClimates,
    timer: TimerService,
) -> None:
    """A started timer sends the event settings at once, a paused one keeps them, a finished or cancelled one sends the end settings."""
    await setup(hass, **{CONF_TIMER_ENTITY: TIMER})

    await timer("start")
    state = hass.states.get(SENSOR)
    assert state.state == "timer"
    assert state.attributes["estimated_ready_time"] == at(8)
    assert climates.pop_calls() == EVENT_CALLS

    await timer("pause")
    await elapse(hass, freezer, at(6, 30))
    await timer("start")
    assert hass.states.get(SENSOR).state == "timer"
    assert climates.pop_calls() == []

    await elapse(hass, freezer, at(7, 30))
    assert hass.states.get(SENSOR).state == "idle"
    assert climates.pop_calls() == END_CALLS

    await timer("start")
    assert climates.pop_calls() == EVENT_CALLS
    await timer("cancel")
    assert hass.states.get(SENSOR).state == "idle"
    assert climates.pop_calls() == END_CALLS


async def test_timer_never_ends_an_event(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    calendar: MockCalendar,
    climates: FakeClimates,
    timer: TimerService,
) -> None:
    """A timer overlapping a preheat or an event sends nothing: its end never ends them, and the previous state comes back when the last one ends."""
    climates.set(HALL, target=19)
    calendar.events = [meeting()]
    entry = await setup(
        hass, **{CONF_TIMER_ENTITY: TIMER, CONF_END_HVAC_MODE: END_PREVIOUS}
    )
    await move(hass, freezer, entry, at(7, 30))
    await timer("start")
    assert climates.pop_calls() == EVENT_CALLS

    await move(hass, freezer, entry, at(8))
    await elapse(hass, freezer, at(8, 30))
    assert hass.states.get(SENSOR).state == "preheat"
    assert climates.pop_calls() == []

    await move(hass, freezer, entry, at(11, 30))
    await timer("start")
    await move(hass, freezer, entry, at(12))
    assert hass.states.get(SENSOR).state == "timer"
    assert climates.pop_calls() == []

    await elapse(hass, freezer, at(12, 30))
    assert hass.states.get(SENSOR).state == "idle"
    assert climates.pop_calls() == [
        (HALL, "heat"),
        (HALL, 19),
        (STAGE, "heat"),
        (STAGE, 17),
    ]


async def test_restart_during_the_timer(
    hass: HomeAssistant,
    calendar: MockCalendar,
    climates: FakeClimates,
    timer: TimerService,
) -> None:
    """A running timer is kept across a restart, even when it is loaded after the schedule."""
    entry = await setup(hass, **{CONF_TIMER_ENTITY: TIMER})
    await timer("start")
    assert climates.pop_calls() == EVENT_CALLS

    assert await hass.config_entries.async_unload(entry.entry_id)
    hass.states.async_remove(TIMER)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(SENSOR).state == "timer"
    assert climates.pop_calls() == []

    await timer("cancel")
    assert hass.states.get(SENSOR).state == "idle"
    assert climates.pop_calls() == END_CALLS


async def test_restart_after_the_timer(
    hass: HomeAssistant,
    calendar: MockCalendar,
    climates: FakeClimates,
    timer: TimerService,
) -> None:
    """A timer which ended while Home Assistant was stopped is ended at startup."""
    entry = await setup(hass, **{CONF_TIMER_ENTITY: TIMER})
    await timer("start")
    climates.pop_calls()

    assert await hass.config_entries.async_unload(entry.entry_id)
    await timer("cancel")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)

    assert hass.states.get(SENSOR).state == "idle"
    assert climates.pop_calls() == END_CALLS
