# r61 · Can a PC keep working when the phone is unavailable?

Date: 2026-12-05 · Author/reviewer: Codex
Repository: app · Reviewed commit: `74b1bbc3`
Code: r61 · Pillar: protect

The broader audit passed 326 tests with disposable records. In a separate Linux drill, the copy process was killed four times at each of seven save points, including immediately before and after the final directory move. After all 28 retries, the source bytes and checkout state matched the originals, and each visible profile held the expected ledger rows.

| Failure or transition | What the test checks |
| --- | --- |
| Phone offline after download, after edits, or after sealing | A new encrypted profile opens from the locally available records with the existing password. Its ledger ID is new. Edits in either profile stay separate. |
| Grant or return acknowledgement lost | The PC can duplicate locally without changing the original checkout or receipt. A completed return uses its frozen candidate. |
| Pairing finished before the first download | The PC explains that it needs a complete local copy. After a move from PC to phone it can use the verified original retained on the PC. |
| PC upgrades with an outstanding checkout | The linked ledger is checked before startup can migrate it. Only the separately staged PC copy migrates. The old working database remains byte-identical. An unknown newer schema fails closed. |
| Missing or truncated download | Borrow checks the saved bytes before requesting authority. Duplication refuses a missing or damaged checkpoint. |
| The phone restarts with a truncated checkpoint during a return | Recovery rebuilds and verifies the checkpoint before accepting the return. The PC can borrow again. |
| Disk fills or the copy process is killed before publication | The chooser exposes no partial profile. A retry publishes an intact one. Abrupt termination can leave an encrypted staging directory outside the chooser. |
| Latest committed edit still in a SQLite write-ahead log | Both an independent copy and the keyed hand-back snapshot include the edit. The legacy single-file return refuses outstanding sidecars. |

The PC can recover only what reached local storage. A separate journal enrollment has its own authority and recovery workflow. Hardware power loss, Windows filesystem durability and Android suspension need the [physical acceptance matrix](../../../../issues/4-edit-journal-and-devices/r11-pairing-hardening/evidence/acceptance.md). The process-kill test exercises an application crash on Linux.

[Fault-injection cases](../../../../tests/test_pc_copy.py) · [Profile-screen round trip](../../../../tests/test_devices_app.py) · [Desktop updater interruption and rollback](../../../../tests/test_desktop_update_helper.py)
