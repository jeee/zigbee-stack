from diyhue_native_zigbee.core.scheduler import RealtimeScheduler


def test_latest_frame_wins_and_queue_is_bounded() -> None:
    scheduler = RealtimeScheduler(max_queue_size=2, staleness_window_seconds=5.0)
    scheduler.enqueue_frame({"1": {"rgb": (255, 0, 0)}}, timestamp=1.0)
    scheduler.enqueue_frame({"1": {"rgb": (0, 255, 0)}}, timestamp=2.0)
    scheduler.enqueue_frame({"2": {"rgb": (0, 0, 255)}}, timestamp=3.0)

    group_updates, updates = scheduler.flush(now=3.01)
    assert group_updates == []
    assert {update.light_id: update.update for update in updates} == {
        "1": {"rgb": (0, 255, 0)},
        "2": {"rgb": (0, 0, 255)},
    }


def test_rate_limit_drops_burst_updates() -> None:
    scheduler = RealtimeScheduler(max_updates_per_second=1.0)
    scheduler.enqueue_frame({"1": {"rgb": (255, 0, 0)}}, timestamp=1.0)
    _, first = scheduler.flush(now=1.0)
    assert len(first) == 1

    scheduler.enqueue_frame({"1": {"rgb": (0, 255, 0)}}, timestamp=1.1)
    _, second = scheduler.flush(now=1.1)
    assert second == []


def test_group_frames_use_latest_value_and_are_separate_from_light_frames() -> None:
    scheduler = RealtimeScheduler(max_queue_size=2, staleness_window_seconds=5.0)
    scheduler.enqueue_group_frame(1, light_ids=("1", "2"), update={"rgb": (255, 0, 0)}, timestamp=1.0)
    scheduler.enqueue_group_frame(1, light_ids=("1", "2"), update={"rgb": (0, 255, 0)}, timestamp=2.0)
    group_updates, light_updates = scheduler.flush(now=2.0)

    assert light_updates == []
    assert len(group_updates) == 1
    assert group_updates[0].group_id == 1
    assert group_updates[0].update == {"rgb": (0, 255, 0)}
