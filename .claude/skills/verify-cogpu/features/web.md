# Web page

A user who avoids the terminal opens one local page to turn a GPU on and off, see what it costs and start a chat in OpenCode.

## Sub-features

- `web-private` answers only the page that holds the key.
- `web-off` opens with the GPU off and requests nothing.
- `web-on` gets the chosen GPU and prepares the model.
- `web-chat` signs in to OpenCode, opens a chat in the folder and returns to the same chat later.
- `web-stop` releases the GPU at once.
- `web-cancel` ends a wait without an error.
- `web-t4` runs the smaller model on a T4.
- `web-either` takes a free L4 when there is no A100.
- `web-error` shows why a request failed and lets the user try again.
- `web-quit` and `web-close` end the page and keep the GPU for 15 minutes.
- `web-kept` shows a GPU left on earlier and turns it off.

## How to get to it (user POV)

- Run `cogpu web` in a project folder. A browser opens.
- Add `--gpu`, `--model`, `--atomic`, `--wait 90`, `--drive`, `--safe` or `--bypass` before opening it.

## Driving it with verify.py

Preconditions:

- `COGPU_BROWSER=no` stops the page from opening in your own browser. The harness sets it.

- **Use the page.** Run `verify.py run web`. It sends the same requests as the buttons.
- **Click it.** Run `scripts/click.py`. It clicks through 20 states in a real headless Chrome, in English and Chinese at once, and checks the text, the language, three widths and double clicks. Add `--out DIR` to keep a screenshot of each state and look at them.
- **Leave it.** Run `verify.py run web-exit`. It uses a real pseudo-terminal for Ctrl+C and for closing the window.
- **Proof.** Read `web/page-*-state.txt` for what the page showed and `web/page-events.jsonl` for what reached Colab.

## Gotchas

- cogpu writes its messages in Chinese, and `lib/words.py` holds the English text for each. `tests/test_words.py` fails when a new message has none.
- `verify.py` does not click. After you change `lib/web.html`, run `click.py` as well. An overlay once covered the switch while every request check passed.
- `scripts/record.py` films the README demos. Run it again when the page looks different.
- The stand-in `opencode` copies the routes of 2.3.2. Try the installed OpenCode as well when you change `Control.chat`.
- The 30 minute timer is covered by `tests/test_web.py`, not here.
