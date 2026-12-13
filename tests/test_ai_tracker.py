from types import SimpleNamespace

from app.config.i18n import TRANSLATIONS
from app.core.ai_tracker import Sam2TrackerEngine


class _FakeTensor:
    def __init__(self, tag: str) -> None:
        self.tag = tag
        self.cloned = False

    def contiguous(self):
        return self

    def clone(self):
        copy = _FakeTensor(self.tag)
        copy.cloned = True
        return copy


def _make_entry(tag: str) -> dict:
    return {
        "high_res_masks": _FakeTensor(f"{tag}:hr"),
        "pred_masks": _FakeTensor(f"{tag}:pred"),
        "maskmem_features": _FakeTensor(f"{tag}:feat"),
        "maskmem_pos_enc": _FakeTensor(f"{tag}:pos"),
        "object_pointer": _FakeTensor(f"{tag}:ptr"),
        "object_score_logits": _FakeTensor(f"{tag}:score"),
    }


def test_prune_streaming_session_keeps_sliding_window_and_cond_frames():
    engine = Sam2TrackerEngine()
    engine._model = SimpleNamespace(
        num_maskmem=7,
        config=SimpleNamespace(max_object_pointers_in_encoder=16),
    )

    session = SimpleNamespace(
        processed_frames={},
        output_dict_per_obj={
            0: {"cond_frame_outputs": {}, "non_cond_frame_outputs": {}},
            1: {"cond_frame_outputs": {}, "non_cond_frame_outputs": {}},
        },
    )

    # Simulate 40 streamed frames; frame 0 and frame 12 are conditioning frames for obj 0
    for f in range(40):
        session.processed_frames[f] = _FakeTensor(f"frame:{f}")
        for obj_idx in (0, 1):
            is_cond = (obj_idx == 0 and f in (0, 12)) or (obj_idx == 1 and f == 0)
            bucket = "cond_frame_outputs" if is_cond else "non_cond_frame_outputs"
            session.output_dict_per_obj[obj_idx][bucket][f] = _make_entry(f"o{obj_idx}_f{f}")
        engine._prune_streaming_session(session, f)

    # All consumed input frames must be released immediately
    assert session.processed_frames == {}

    # Conditioning frames stay intact (minus unused high_res_masks/pred_masks) and cloned
    cond0 = session.output_dict_per_obj[0]["cond_frame_outputs"]
    assert set(cond0.keys()) == {0, 12}
    for cf in cond0.values():
        assert "high_res_masks" not in cf
        assert "pred_masks" not in cf
        assert cf["maskmem_features"].cloned is True
        assert cf["maskmem_pos_enc"].cloned is True
        assert "object_pointer" in cf

    # Non-conditioning frames: at f=39, pointer_cutoff=23 (keep 24..39), spatial_cutoff=32 (keep spatial 33..39)
    non_cond1 = session.output_dict_per_obj[1]["non_cond_frame_outputs"]
    assert min(non_cond1.keys()) == 24
    assert max(non_cond1.keys()) == 39
    for idx, entry in non_cond1.items():
        assert "high_res_masks" not in entry
        assert "pred_masks" not in entry
        assert "object_pointer" in entry
        if idx <= 32:
            assert "maskmem_features" not in entry
            assert "maskmem_pos_enc" not in entry
        else:
            assert "maskmem_features" in entry
            assert "maskmem_pos_enc" in entry


def test_i18n_keys_parity():
    base_keys = set(TRANSLATIONS["zh_TW"].keys())
    for lang in ("ja", "en"):
        assert set(TRANSLATIONS[lang].keys()) == base_keys


def test_sanitize_fps_arg():
    from app.core.ai_tracker import sanitize_fps_arg

    assert sanitize_fps_arg(60.0, "60/1") == "60/1"
    assert sanitize_fps_arg(59.9400599, "60000/1001") == "60000/1001"
    # Huge VFR fraction (e.g. phone 59.96 fps) gets cleanly reduced with small denominator
    vfr = sanitize_fps_arg(59.96, "19130000/319046")
    num, den = (int(x) for x in vfr.split("/"))
    assert den <= 1001 and abs((num / den) - 59.96) < 0.01
