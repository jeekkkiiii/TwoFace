"""The CPU and GPU bars under Voice in the control panel."""
from unittest import mock

from twoface import sysstats


def test_proc_stat_counts_idle_and_iowait_as_idle():
    text = "cpu  100 0 50 800 50 0 0 0 0 0\ncpu0 50 0 25 400 25 0 0 0 0 0\n"
    assert sysstats.parse_proc_stat(text) == (850, 1000)


def test_cpu_busy_between_two_readings():
    assert sysstats.cpu_busy((850, 1000), (900, 1200)) == 75.0
    assert sysstats.cpu_busy(None, (900, 1200)) is None
    assert sysstats.cpu_busy((900, 1200), (900, 1200)) is None  # no time passed


def test_gpu_is_the_busiest_engine_summed_over_programs():
    luid = "luid_0x00000000_0x0000D1A5"
    items = [
        (f"pid_100_{luid}_phys_0_eng_0_engtype_3D", 30.0),
        (f"pid_200_{luid}_phys_0_eng_0_engtype_3D", 25.0),       # same engine, another program: adds up
        (f"pid_100_{luid}_phys_0_eng_3_engtype_VideoDecode", 40.0),
        (f"pid_300_luid_0x00000000_0x0000BEEF_phys_0_eng_0_engtype_3D", 10.0),  # another GPU
    ]
    assert sysstats.busiest_engine(items) == 55.0


def test_gpu_never_shows_over_100_or_nothing():
    luid = "luid_0x00000000_0x0000D1A5"
    assert sysstats.busiest_engine([(f"pid_1_{luid}_phys_0_eng_0_engtype_3D", 70.0),
                                    (f"pid_2_{luid}_phys_0_eng_0_engtype_3D", 60.0)]) == 100.0
    assert sysstats.busiest_engine([]) is None
    assert sysstats.busiest_engine([("_Total", 5.0)]) is None


def test_sample_without_a_gpu_reader_still_gives_cpu():
    with mock.patch.object(sysstats, "_open_gpu", return_value=None), \
         mock.patch.object(sysstats, "_cpu_times", side_effect=[(850, 1000), (900, 1200)]):
        s = sysstats.SystemStats()
        assert s.sample() == {"type": "perf", "cpu": 75.0, "gpu": None}


def test_a_gpu_reader_that_breaks_is_dropped():
    broken = mock.Mock()
    broken.read.side_effect = OSError("driver went away")
    with mock.patch.object(sysstats, "_open_gpu", return_value=broken):
        s = sysstats.SystemStats()
        assert s.sample()["gpu"] is None
        assert s.sample()["gpu"] is None
    assert broken.read.call_count == 1
    broken.close.assert_called_once()


def test_real_sample_has_the_right_shape():
    s = sysstats.SystemStats()
    out = s.sample()
    assert out["type"] == "perf"
    assert out["cpu"] is None or 0 <= out["cpu"] <= 100
    assert out["gpu"] is None or 0 <= out["gpu"] <= 100
