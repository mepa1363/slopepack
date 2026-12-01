# Chat fixtures

Each file is the shape of an Anthropic Messages API response with one `edit_ops` tool_use block.
They are hand-written (not recorded from the live service) so tests never need a key or the
network. The `FakeProvider` in `tests/studio/test_chat.py` returns them in place of a real call.
