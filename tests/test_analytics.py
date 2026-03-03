from app.analytics import AnalyticsEngine



def _det(bbox=(0, 0, 10, 10), conf=0.8, cls="car"):
    return {"bbox": bbox, "confidence": conf, "class_name": cls}



def test_density_and_avg_confidence_are_computed():
    engine = AnalyticsEngine(low_density_threshold=2, high_density_threshold=4)

    live, minute_metric, alert = engine.process_frame(
        [_det(conf=0.6), _det(bbox=(20, 0, 30, 10), conf=0.8)],
        now_ts=100.0,
    )

    assert minute_metric is None
    assert alert is None
    assert live["density"] == 2
    assert live["detection_count"] == 2
    assert live["avg_confidence"] == 0.7



def test_congestion_low_medium_high_thresholds():
    engine = AnalyticsEngine(low_density_threshold=2, high_density_threshold=4)

    low, _, _ = engine.process_frame([_det()], now_ts=100.0)
    medium, _, _ = engine.process_frame([_det(), _det(bbox=(20, 0, 30, 10))], now_ts=101.0)
    high, _, _ = engine.process_frame(
        [
            _det(),
            _det(bbox=(20, 0, 30, 10)),
            _det(bbox=(40, 0, 50, 10)),
            _det(bbox=(60, 0, 70, 10)),
        ],
        now_ts=102.0,
    )

    assert low["congestion_level"] == "LOW"
    assert medium["congestion_level"] == "MEDIUM"
    assert high["congestion_level"] == "HIGH"



def test_flow_rate_tracks_new_entries_not_stable_tracks():
    engine = AnalyticsEngine(track_distance_px=100.0, track_ttl_sec=3.0)

    live1, _, _ = engine.process_frame([_det()], now_ts=100.0)
    # Same object moved slightly should match existing track
    live2, _, _ = engine.process_frame([_det(bbox=(2, 2, 12, 12))], now_ts=101.0)

    assert live1["flow_rate"] == 1
    assert live2["flow_rate"] == 1



def test_flow_window_drops_entries_older_than_60s():
    engine = AnalyticsEngine(track_distance_px=1.0, track_ttl_sec=0.1)

    engine.process_frame([_det()], now_ts=0.0)
    live, _, _ = engine.process_frame([_det(bbox=(100, 100, 110, 110))], now_ts=61.0)

    assert live["flow_rate"] == 1



def test_minute_metric_emits_on_minute_boundary():
    engine = AnalyticsEngine(low_density_threshold=2, high_density_threshold=5)

    engine.process_frame([_det()], now_ts=119.0)
    _, minute_metric, _ = engine.process_frame([_det()], now_ts=120.0)

    assert minute_metric is not None
    assert minute_metric["ts"] == 60.0
    assert "flow_rate" in minute_metric



def test_high_minute_peak_emits_alert():
    engine = AnalyticsEngine(low_density_threshold=2, high_density_threshold=3)

    # Push previous minute with high density peak
    engine.process_frame([_det(), _det(bbox=(20, 0, 30, 10)), _det(bbox=(40, 0, 50, 10))], now_ts=179.0)
    _, _, alert = engine.process_frame([_det()], now_ts=180.0)

    assert alert is not None
    assert alert["congestion_level"] == "HIGH"



def test_live_metric_snapshot_returns_latest_values():
    engine = AnalyticsEngine()

    engine.process_frame([_det(conf=0.9)], now_ts=50.0)
    snapshot = engine.get_live_metric()

    assert snapshot["density"] == 1
    assert snapshot["avg_confidence"] == 0.9



def test_track_cleanup_allows_reentry_after_ttl():
    engine = AnalyticsEngine(track_distance_px=100, track_ttl_sec=0.5)

    engine.process_frame([_det()], now_ts=10.0)
    live, _, _ = engine.process_frame([_det()], now_ts=11.0)

    assert live["flow_rate"] == 2
