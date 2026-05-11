from diyhue_native_zigbee.core.codec import CommandEnvelope


def test_command_envelope_roundtrip() -> None:
    envelope = CommandEnvelope(name="move_to_color", args=(1000, 2000, 4), kwargs={"foo": "bar"})
    restored = CommandEnvelope.from_bytes(envelope.to_bytes())
    assert restored == envelope
