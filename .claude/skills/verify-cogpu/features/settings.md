# Settings

A user changes personal defaults in a menu or with one command, and the next chat uses them. Nothing contacts Colab.

## Sub-features

- `menu-save` saves a model chosen in the menu.
- `menu-discard` drops changes on Q.
- `yolo-confirm` keeps YOLO off unless the user types `YOLO`.
- `config-invalid` refuses unknown values.
- `settings-no-gpu` never contacts Colab.
- `settings-apply` uses the saved model in the next chat.

## How to get to it (user POV)

- Run `cogpu settings` in a terminal.
- Run `cogpu config`, `cogpu config <name> <value>` or `cogpu config reset`.

## Driving it with verify.py

Preconditions:

- No `settings.json` exists.

- **Save.** Run `verify.py run settings`. The menu receives `1`, `2`, `s`. `cogpu config` then shows `AtomicChat`.
- **Discard.** The menu receives `1`, `1`, `q`. `cogpu config` still shows `AtomicChat`.
- **Refuse YOLO.** The menu receives `3`, `2`, `s`, `no`. `settings.json` keeps `"bypass": "off"`.
- **Use the default.** `cogpu --gpu A100` launches `qwen4-atomic`.
- **Proof.** Read `settings/menu-*.txt` and `settings/menu-events.jsonl`.

## Gotchas

- The menu needs a terminal. With piped input `cogpu settings` only prints the values.
- `cogpu config bypass on` enables YOLO without the typed confirmation. It prints a warning.
- Saved settings apply to every project of that user.
